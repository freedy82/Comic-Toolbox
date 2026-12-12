import concurrent.futures
import importlib
import os.path
import re
import subprocess
import threading
import time
from abc import abstractmethod
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from queue import Empty, Queue
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

import bs4
from PIL import Image, ImageOps
from PyQt6.QtCore import QThread, pyqtSignal

# PyExecJS launches Node through this module-local Popen reference. Keep its
# pipes and error handling, but suppress Windows console creation for JS jobs.
# This covers both current and legacy 8comic decoders without changing the
# global subprocess launcher or modifying the installed PyExecJS package.
if os.name == "nt":
    import execjs._external_runtime as _execjs_external_runtime

    _execjs_external_runtime.Popen = partial(subprocess.Popen, creationflags=subprocess.CREATE_NO_WINDOW)

from models.const import BY_PASS_DOWNLOAD, DOWNLOAD_IMAGES_PER_BOOK, IMAGE_EXTS, MY_CONFIG, TRSM, submit_download
from models.naming import comic_folder_name
from models.webbot import BrowserVerificationError


class Site(QThread):
    BYPASS_ANTI_BAN_SLEEP = False
    DOWNLOAD_WORKER_OVERRIDE = None
    SEARCH_CONFIG = None

    chapter_trigger = pyqtSignal(str, int, int)
    chapter_finished = pyqtSignal()
    chapter_canceled = pyqtSignal()
    page_trigger = pyqtSignal(str)
    page_progress = pyqtSignal(int, int)
    # reformat to global
    book_title = "unknown"
    book_author = "unknown"

    def __init__(self, web_bot):
        super().__init__()
        self._web_bot = web_bot
        self._home_url = ""
        self._book_id = ""
        self._site_name = ""
        self._main_url = ""
        self._sample_url = []
        self._code_page = "utf-8"
        self._default_image_format = "jpg"
        self._cookies = {}
        self._accept_language = ""
        self._stop_flag = False
        self._is_overwrite = False
        self._image_format = ""
        self._is_need_nodejs = False
        self._current_finish_download = 0
        self._final_total_download = 0
        self._download_executor = None
        self._download_progress_lock = threading.Lock()

    # normal method
    def get_site_name(self):
        return self._site_name

    def set_site_name(self, new_site_name):
        self._site_name = new_site_name

    def get_home_url(self):
        return self._home_url

    def get_sample_url(self):
        return self._sample_url

    def get_main_url(self):
        return self._main_url

    def set_main_url(self, new_main_url):
        self._main_url = new_main_url

    def set_is_overwrite(self, is_overwrite):
        self._is_overwrite = is_overwrite

    def set_image_format(self, image_format):
        self._image_format = image_format if image_format in ("jpg", "png") else ""

    def get_is_need_nodejs(self):
        return self._is_need_nodejs

    def get_search_name(self):
        return self.SEARCH_CONFIG.get("name", self._site_name) if self.SEARCH_CONFIG else self._site_name

    def get_search_url(self, keyword, page=1):
        config = self.SEARCH_CONFIG
        query = dict(config.get("parameters", {}))
        query[config["keyword_parameter"]] = keyword
        if config.get("page_parameter") and page > 1:
            query[config["page_parameter"]] = str(page)
        return urljoin(self._home_url, config["path"]) + "?" + urlencode(query)

    def search(self, keyword, page=1):
        config = self.SEARCH_CONFIG
        if not config or self._stop_flag:
            return {"results": [], "next_page": None}
        url = self.get_search_url(keyword, page)
        source = self._web_bot.get_web_content(
            url=url,
            ref=self._home_url + "/",
            cookie=self._cookies,
            code_page=self._code_page,
            headers={"Accept-Language": self._accept_language} if self._accept_language else None,
            raise_errors=True,
            cancel_check=lambda: self._stop_flag,
        )
        if self._stop_flag:
            return {"results": [], "next_page": None}
        if not source:
            raise ValueError(TRSM("Could not load search results."))
        soup = self.get_search_soup(source)
        results, seen = [], set()
        for link in soup.select(config["result_selector"]):
            result_url = self.get_search_result_url(urljoin(url, link.get("href", "")))
            if not result_url:
                continue
            title_node = link.select_one(config["title_selector"]) if config.get("title_selector") else link
            title_node = title_node or link
            title = link.get("title") or title_node.get(config.get("title_attribute", "title"))
            title = " ".join((title or title_node.get_text(" ", strip=True)).split())
            if not title or result_url in seen:
                continue
            seen.add(result_url)
            results.append({"title": title, "url": result_url, "site": self.get_search_name()})
        return {"results": results, "next_page": self.get_search_next_page(soup, url, keyword, page, results)}

    def get_search_soup(self, source):
        return bs4.BeautifulSoup(source, "html.parser")

    def _is_search_site_url(self, candidate):
        parsed = urlsplit(candidate)
        return (
            parsed.scheme in ("http", "https")
            and (parsed.hostname or "").removeprefix("www.") == urlsplit(self._home_url).hostname.removeprefix("www.")
            and not parsed.username
            and not parsed.password
        )

    def get_search_result_url(self, candidate):
        config = self.SEARCH_CONFIG
        parsed = urlsplit(candidate)
        if not self._is_search_site_url(candidate) or not re.fullmatch(config["result_path"], parsed.path):
            return ""
        query = parse_qs(parsed.query)
        if any(query.get(key) != [value] for key, value in config.get("result_query_values", {}).items()):
            return ""
        for key, pattern in config.get("result_query_patterns", {}).items():
            values = query.get(key, [])
            if len(values) != 1 or not re.fullmatch(pattern, values[0]):
                return ""
        preserved = [
            (key, query[key][0])
            for key in config.get("result_query_parameters", ())
            if len(query.get(key, [])) == 1
        ]
        return parsed._replace(query=urlencode(preserved), fragment="").geturl()

    def get_search_next_page(self, soup, url, keyword, page, results):
        config = self.SEARCH_CONFIG
        if results and config.get("page_parameter"):
            for link in soup.select("a[href]"):
                candidate = urljoin(url, link["href"])
                parsed = urlsplit(candidate)
                query = parse_qs(parsed.query)
                candidate_keyword = query.get(config["keyword_parameter"], [])
                expected_keyword = [keyword]
                if config.get("pagination_keyword_casefold"):
                    candidate_keyword = [value.casefold() for value in candidate_keyword]
                    expected_keyword = [keyword.casefold()]
                if (
                    self._is_search_site_url(candidate)
                    and parsed.path.rstrip("/") == config["path"].rstrip("/")
                    and candidate_keyword == expected_keyword
                    and query.get(config["page_parameter"]) == [str(page + 1)]
                    and all(
                        query.get(key) == [str(value)]
                        for key, value in config.get("pagination_parameters", config.get("parameters", {})).items()
                    )
                ):
                    return page + 1
        return None

    def get_anti_ban_sleep(self, option):
        if self.BYPASS_ANTI_BAN_SLEEP:
            return 0.0
        return MY_CONFIG.getfloat("anti-ban", option)

    def get_download_workers(self):
        if self.BYPASS_ANTI_BAN_SLEEP and self.DOWNLOAD_WORKER_OVERRIDE is not None:
            return self.DOWNLOAD_WORKER_OVERRIDE
        return MY_CONFIG.getint("anti-ban", "download_worker")

    @contextmanager
    def download_worker_pool(self):
        if not self.BYPASS_ANTI_BAN_SLEEP or self.DOWNLOAD_WORKER_OVERRIDE is None:
            yield
            return
        # Keep profile overrides separate from the shared settings-controlled pool.
        with concurrent.futures.ThreadPoolExecutor(max_workers=self.get_download_workers()) as executor:
            self._download_executor = executor
            try:
                yield
            finally:
                self._download_executor = None

    def _submit_download(self, function, *args, **kwargs):
        if self._download_executor is not None:
            return self._download_executor.submit(function, *args, **kwargs)
        return submit_download(function, *args, **kwargs)

    def parse_list(self):
        self._book_id = self.get_book_id_from_url(self._main_url)
        if self._book_id == "":
            return {}

        self._main_url = self.get_main_url_from_book_id()

        self._web_bot.set_accept_language(self._accept_language)
        html_code = self._web_bot.get_web_content(url=self._main_url, code_page=self._code_page, cookie=self._cookies)
        lists = {}
        if html_code is not None and html_code != "":
            self.book_title = self.get_book_title_from_html(html_code)
            self.book_title = "".join(e for e in self.book_title if e.isalnum() or e == " ")
            self.book_author = self.get_book_author_from_html(html_code)
            lists = self.get_book_item_list_from_html(html_code, self._main_url)
            if lists is not None:
                lists["title"] = self.book_title
                lists["author"] = self.book_author

        return lists

    def download_item(self, item, title="", item_type=""):
        self._stop_flag = False
        title = comic_folder_name(item.get("folder_title", title))
        folder_type = "chapter" if item_type == "uncensored_chapter" else item_type

        if item_type == "book":
            tmp_output_dir = folder_type + "-" + item["index"].zfill(int(MY_CONFIG.get("general", "book_padding")))
        else:
            tmp_output_dir = folder_type + "-" + item["index"].zfill(int(MY_CONFIG.get("general", "chapter_padding")))

        output_dir = os.path.join(MY_CONFIG.get("general", "download_folder"), title, tmp_output_dir)
        if "is_single" in item and item["is_single"]:
            output_dir = os.path.join(MY_CONFIG.get("general", "download_folder"), title)
        Path(output_dir).mkdir(parents=True, exist_ok=True)

        self._web_bot.set_accept_language(self._accept_language)
        html_code = self._web_bot.get_web_content(
            url=item["url"],
            ref=item["ref"],
            code_page=self._code_page,
            cookie=self._cookies,
            headers=item.get("headers"),
            cancel_check=lambda: self._stop_flag,
        )
        results = self.get_image_list_from_html(html_code=html_code, url=item["url"])
        if "images" in results:
            self.download_image_lists(results["images"], output_dir)
        if "pages" in results:
            self.download_single_page_image_from_list(results["pages"], output_dir)

        return output_dir

    # flow 1
    def download_image_lists(self, image_urls, output_dir):

        self._final_total_download = 0
        self._current_finish_download = 0
        if not BY_PASS_DOWNLOAD:
            tasks = {}
            for idx, image_url in enumerate(image_urls, start=1):
                ext = self._image_format or self.get_ext(image_url["url"], self._default_image_format)
                target_file = os.path.join(
                    output_dir.rstrip(), str(idx).zfill(int(MY_CONFIG.get("general", "image_padding"))) + "." + ext
                )

                if self._existing_download_file(target_file) is None:
                    self._final_total_download += 1
                    task = self._submit_download(
                        self._download_image_file, image_url["url"], target_file, image_url["ref"], image_url
                    )
                    tasks[task] = target_file

                # break on # of page
                if idx >= DOWNLOAD_IMAGES_PER_BOOK > 0:
                    break

            if len(image_urls) > 0:
                message = TRSM("Total: %d, need download: %d, skip: %d") % (
                    len(image_urls),
                    self._final_total_download,
                    len(image_urls) - self._final_total_download,
                )
                self.chapter_trigger.emit(message, self._current_finish_download, self._final_total_download)
            else:
                # display a warning message
                message = TRSM("Either web page format was changed or the site was required install Node.JS")
                self.chapter_trigger.emit(message, self._current_finish_download, self._final_total_download)

            # wait finish download
            for future in concurrent.futures.as_completed(tasks):
                data = None
                try:
                    data = future.result()
                except BrowserVerificationError as error:
                    self.stop()
                    self.chapter_trigger.emit(
                        TRSM(str(error)), self._current_finish_download, self._final_total_download
                    )
                    continue
                except Exception as error:
                    self.chapter_trigger.emit(
                        TRSM(str(error)), self._current_finish_download, self._final_total_download
                    )
                self._finish_image_download(data, tasks[future])

        return output_dir

    def _finish_image_download(self, result, target_file, existing=False):
        # Progress counts processed files, including failures skipped after
        # retries. Serialize updates from the single-page download workers.
        with self._download_progress_lock:
            if self._stop_flag:
                return
            self._current_finish_download += 1
            if result is None:
                message = TRSM("Skipped failed image: %s (%d/%d)")
                filename = target_file
            else:
                message = TRSM("Exist: %s (%d/%d)" if existing else "Saved to: %s (%d/%d)")
                filename = result
            message = message % (filename, self._current_finish_download, self._final_total_download)
            self.chapter_trigger.emit(message, self._current_finish_download, self._final_total_download)

    @staticmethod
    def _image_extension(image_format, current_suffix=""):
        current_suffix = current_suffix.lower()
        if Image.EXTENSION.get(current_suffix) == image_format:
            return current_suffix
        preferred = {"JPEG": ".jpg", "TIFF": ".tiff", "JPEG2000": ".jp2"}
        return preferred.get(image_format) or next(
            (extension for extension, name in Image.EXTENSION.items() if name == image_format),
            "." + image_format.lower(),
        )

    def _existing_download_file(self, target_file):
        if self._is_overwrite:
            return None
        target = Path(target_file)
        candidates = [target]
        if not self._image_format:
            candidates.extend(
                target.with_suffix("." + extension)
                for extension in (*IMAGE_EXTS, "avif", "bmp", "tif", "tiff", "jp2", "mpo")
                if "." + extension != target.suffix.lower()
            )
        for candidate in candidates:
            if not candidate.is_file():
                continue
            try:
                with Image.open(candidate) as image:
                    if self._image_format:
                        expected = "JPEG" if self._image_format == "jpg" else "PNG"
                        if image.format == expected:
                            return candidate
                        continue
                    extension = self._image_extension(image.format, candidate.suffix)
                corrected = candidate.with_suffix(extension)
                if corrected != candidate:
                    if corrected.exists():
                        continue
                    candidate.rename(corrected)
                return corrected
            except (OSError, ValueError, SyntaxError, EOFError):
                continue
        return None

    def _download_image_file(self, image_url, target_file, page_ref, download_info=None):
        if self._stop_flag:
            return None
        temporary_files = []
        try:
            target = Path(target_file)
            source_ext = self.get_ext(image_url, self._default_image_format)
            with NamedTemporaryFile(dir=target.parent, suffix="." + source_ext, delete=False) as stream:
                source = Path(stream.name)
            temporary_files.append(source)
            # Site restoration runs first. Pillow identifies the resulting
            # bytes independently of the URL or the temporary file extension.
            retries = max(0, MY_CONFIG.getint("general", "max_retry"))
            for attempt in range(retries + 1):
                if self._stop_flag:
                    return None
                original = None
                try:
                    result = self.download_image(image_url, source.as_posix(), page_ref, download_info)
                    if result is None or self._stop_flag:
                        return None
                    original = Image.open(source)
                    original.load()
                except (OSError, ValueError, SyntaxError, EOFError) as error:
                    if original is not None:
                        original.close()
                    if attempt >= retries:
                        raise
                    self.chapter_trigger.emit(
                        TRSM("Retrying unreadable image %s (%d/%d): %s")
                        % (image_url, attempt + 1, retries, str(error)),
                        self._current_finish_download,
                        self._final_total_download,
                    )
                else:
                    break
            replacement = source
            with original:
                if self._image_format:
                    expected = "JPEG" if self._image_format == "jpg" else "PNG"
                    if original.format != expected:
                        with NamedTemporaryFile(dir=target.parent, suffix=target.suffix, delete=False) as stream:
                            replacement = Path(stream.name)
                        temporary_files.append(replacement)
                        self._save_forced_image(original, replacement)
                else:
                    target = target.with_suffix(self._image_extension(original.format, target.suffix))
            if self._stop_flag:
                return None
            # Matching/unchanged images retain their bytes; only their filename
            # may change. Never publish unreadable or partly converted data.
            os.replace(replacement, target)
            return target.as_posix()
        except BrowserVerificationError:
            self.stop()
            raise
        except Exception as error:
            if self._image_format:
                message = TRSM("Could not save downloaded image %s as %s: %s") % (
                    target_file,
                    self._image_format.upper(),
                    str(error),
                )
            else:
                message = TRSM("Could not save downloaded image %s: %s") % (target_file, str(error))
            self.chapter_trigger.emit(
                message,
                self._current_finish_download,
                self._final_total_download,
            )
            return None
        finally:
            for temporary in temporary_files:
                temporary.unlink(missing_ok=True)

    def _save_forced_image(self, original, target):
        with ImageOps.exif_transpose(original) as image:
            options = {"icc_profile": image.info["icc_profile"]} if image.info.get("icc_profile") else {}
            if self._image_format == "jpg":
                options["quality"] = MY_CONFIG.getint("general", "jpg_quality")
                if "A" in image.getbands() or "transparency" in image.info:
                    with image.convert("RGBA") as rgba, Image.new("RGB", image.size, "white") as rgb:
                        with rgba.getchannel("A") as alpha:
                            rgb.paste(rgba, mask=alpha)
                        rgb.save(target, format="JPEG", **options)
                else:
                    with image.convert("RGB") as rgb:
                        rgb.save(target, format="JPEG", **options)
            elif image.mode in ("1", "L", "LA", "P", "RGB", "RGBA", "I", "I;16"):
                image.save(target, format="PNG", **options)
            else:
                with image.convert("RGB") as rgb:
                    rgb.save(target, format="PNG", **options)

    def download_image(self, image_url, target_file, page_ref, download_info=None):
        if not self._stop_flag:
            try:
                data = self._web_bot.get_web_content_raw(
                    url=image_url,
                    ref=page_ref,
                    cookie=self._cookies,
                    headers=download_info.get("headers") if download_info else None,
                    cancel_check=lambda: self._stop_flag,
                )
            except BrowserVerificationError:
                if self._stop_flag:
                    return None
                self.stop()
                raise
            if self._stop_flag:
                return None
            if data and not self._stop_flag:
                target_file = Path(target_file).as_posix()
                with open(target_file, mode="wb") as fp:
                    fp.write(data)
                if download_info and "post_download_action" in download_info and download_info["post_download_action"]:
                    post_download_action = download_info["post_download_action"]
                    post_download_action(target_file, image_url)
                delay = self.get_anti_ban_sleep("image_sleep")
                if delay > 0.0:
                    time.sleep(delay)
                return target_file
            else:
                message = TRSM("Download failed from %s to %s") % (image_url, target_file)
                self.chapter_trigger.emit(message, self._current_finish_download, self._final_total_download)
        return None

    # flow 2
    def download_single_page_image_from_list(self, page_list, target_folder):
        if not BY_PASS_DOWNLOAD:
            self._final_total_download = 0
            self._current_finish_download = 0
            jobs = Queue()

            for idx, page in enumerate(page_list, start=1):
                page["file"] = os.path.join(
                    target_folder.rstrip(), str(idx).zfill(int(MY_CONFIG.get("general", "image_padding")))
                )
                page["file"] = Path(page["file"]).as_posix()
                extension = self._image_format or self._default_image_format
                if self._existing_download_file(page["file"] + "." + extension) is None:
                    # unknown need 2 args!!!
                    jobs.put(page)

            self._final_total_download = jobs.qsize()
            message = TRSM("Total: %d, need download: %d, skip: %d") % (
                len(page_list),
                self._final_total_download,
                len(page_list) - self._final_total_download,
            )
            self.chapter_trigger.emit(message, self._current_finish_download, self._final_total_download)

            for i in range(self.get_download_workers()):
                worker = threading.Thread(target=self.download_single_page_image_from_page, args=(jobs,))
                worker.start()

            jobs.join()

    def download_single_page_image_from_page(self, queue):
        while True:
            try:
                page = queue.get_nowait()
            except Empty:
                return
            target_file = page["file"]
            try:
                if self._stop_flag:
                    continue
                html_code = self._web_bot.get_web_content(
                    url=page["url"],
                    ref=page["ref"],
                    code_page=self._code_page,
                    cookie=self._cookies,
                    cancel_check=lambda: self._stop_flag,
                )
                img_url = self.get_single_page_image_from_html(html_code, page["url"])
                if not img_url:
                    self._finish_image_download(None, target_file)
                    continue
                ext = self._image_format or self.get_ext(img_url, self._default_image_format)
                target_file += "." + ext
                if BY_PASS_DOWNLOAD:
                    continue

                existing = self._existing_download_file(target_file)
                if existing is None:
                    task = self._submit_download(self._download_image_file, img_url, target_file, page["ref"], page)
                    self._finish_image_download(task.result(), target_file)
                else:
                    self._finish_image_download(existing.as_posix(), target_file, existing=True)

                delay = self.get_anti_ban_sleep("image_sleep")
                if delay > 0.0 and not self._stop_flag:
                    time.sleep(delay)
            except BrowserVerificationError as error:
                self.stop()
                self.chapter_trigger.emit(
                    TRSM(str(error)), self._current_finish_download, self._final_total_download
                )
            except Exception as error:
                if not self._stop_flag:
                    self.chapter_trigger.emit(
                        TRSM(str(error)), self._current_finish_download, self._final_total_download
                    )
                    self._finish_image_download(None, target_file)
            finally:
                queue.task_done()

    # should call from child
    def get_main_url_from_book_id(self):
        return self._main_url

    def get_single_page_image_from_html(self, html_code, url):
        return ""

    # action
    def stop(self):
        self._stop_flag = True

    # @abstractmethod

    # 	pass

    @abstractmethod
    def get_book_id_from_url(self, url):
        return ""

    @abstractmethod
    def get_book_title_from_html(self, html_code):
        return "unknown"

    @abstractmethod
    def get_book_author_from_html(self, html_code):
        return "unknown"

    @abstractmethod
    def get_book_item_list_from_html(self, html_code, url):
        return {}

    @abstractmethod
    def get_image_list_from_html(self, html_code, url):
        return {}

    @staticmethod
    def get_ext(image_url, default="jpg", allow=IMAGE_EXTS):
        url = image_url.split("?")[0]
        ext = url.rsplit(".", 1)[-1].lower()
        if ext in allow:
            return ext
        return default

    @staticmethod
    def find_all_sites_class():
        for file in os.listdir(os.path.join(os.path.dirname(__file__), "sites")):
            if re.match(r"^[a-zA-Z].*?\.py(c)?$", file) and file != "empty.py" and file != "empty.pyc":
                importlib.import_module(".sites.{}".format(file.split(".")[0]), __package__)
        if os.path.isdir(os.path.join(os.path.dirname(__file__), "test_sites")):
            for file in os.listdir(os.path.join(os.path.dirname(__file__), "test_sites")):
                if re.match(r"^[a-zA-Z].*?\.py(c)?$", file) and file != "empty.py" and file != "empty.pyc":
                    importlib.import_module(".test_sites.{}".format(file.split(".")[0]), __package__)
        return [site_class for site_class in Site.__subclasses__()]

    @staticmethod
    def remove_html(html_code):
        return re.sub("<[^<]+?>", "", html_code)

    @classmethod
    def init_site_by_url(cls, url, web_bot):
        all_sites_class = cls.find_all_sites_class()
        for site_class in all_sites_class:
            if site_class.is_url_from_this_site(url=url):
                site_obj = site_class(web_bot)
                site_obj.set_main_url(url)
                return site_obj
        return None

    @classmethod
    def get_all_sites_class(cls):
        return cls.find_all_sites_class()

    @classmethod
    def get_all_sites_object(cls, web_bot):
        results = []
        all_sites_class = cls.find_all_sites_class()
        for site_class in all_sites_class:
            results.append(site_class(web_bot))
        return results

    @classmethod
    def is_url_from_this_site(cls, url):
        if any(tmp_str in url for tmp_str in cls.URL_MATCH):
            return True
        return False
