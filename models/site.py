import concurrent.futures
import glob
import importlib
import os.path
import re
import subprocess
import threading
import time
from abc import abstractmethod
from functools import partial
from pathlib import Path
from queue import Queue
from tempfile import NamedTemporaryFile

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

        if item_type == "book":
            tmp_output_dir = item_type + "-" + item["index"].zfill(int(MY_CONFIG.get("general", "book_padding")))
        else:
            tmp_output_dir = item_type + "-" + item["index"].zfill(int(MY_CONFIG.get("general", "chapter_padding")))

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
            tasks = []
            for idx, image_url in enumerate(image_urls, start=1):
                ext = self._image_format or self.get_ext(image_url["url"], self._default_image_format)
                target_file = os.path.join(
                    output_dir.rstrip(), str(idx).zfill(int(MY_CONFIG.get("general", "image_padding"))) + "." + ext
                )

                if self._is_overwrite or not os.path.isfile(target_file):
                    self._final_total_download += 1
                    task = submit_download(
                        self._download_image_file, image_url["url"], target_file, image_url["ref"], image_url
                    )
                    tasks.append(task)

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
                try:
                    data = future.result()
                except Exception as exc:
                    if isinstance(exc, BrowserVerificationError):
                        self.stop()
                        self.chapter_trigger.emit(
                            TRSM(str(exc)), self._current_finish_download, self._final_total_download
                        )
                else:
                    if data is not None:
                        self._current_finish_download += 1
                        message = TRSM("Saved to: %s (%d/%d)") % (
                            data,
                            self._current_finish_download,
                            self._final_total_download,
                        )
                        self.chapter_trigger.emit(message, self._current_finish_download, self._final_total_download)

        return output_dir

    def _download_image_file(self, image_url, target_file, page_ref, download_info=None):
        if not self._image_format:
            return self.download_image(image_url, target_file, page_ref, download_info)
        temporary_files = []
        try:
            target = Path(target_file)
            source_ext = self.get_ext(image_url, self._default_image_format)
            with NamedTemporaryFile(dir=target.parent, suffix="." + source_ext, delete=False) as stream:
                source = Path(stream.name)
            temporary_files.append(source)
            # Preserve the source extension while the site restores its image.
            # Conversion runs only after that processing succeeds.
            result = self.download_image(image_url, source.as_posix(), page_ref, download_info)
            if result is None or self._stop_flag:
                return None
            expected = "JPEG" if self._image_format == "jpg" else "PNG"
            replacement = source
            with Image.open(source) as original:
                if original.format != expected:
                    with NamedTemporaryFile(dir=target.parent, suffix=target.suffix, delete=False) as stream:
                        replacement = Path(stream.name)
                    temporary_files.append(replacement)
                    self._save_forced_image(original, replacement)
            if self._stop_flag:
                return None
            # Already matching images keep their original bytes. Publish a
            # converted image only after it has been completely encoded.
            os.replace(replacement, target)
            return target.as_posix()
        except BrowserVerificationError:
            self.stop()
            raise
        except Exception as error:
            self.stop()
            self.chapter_trigger.emit(
                TRSM("Could not save downloaded image %s as %s: %s")
                % (target_file, self._image_format.upper(), str(error)),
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
                self.stop()
                raise
            if data and not self._stop_flag:
                target_file = Path(target_file).as_posix()
                with open(target_file, mode="wb") as fp:
                    fp.write(data)
                if download_info and "post_download_action" in download_info and download_info["post_download_action"]:
                    post_download_action = download_info["post_download_action"]
                    post_download_action(target_file, image_url)
                if float(MY_CONFIG.get("anti-ban", "image_sleep")) > 0.0:
                    time.sleep(float(MY_CONFIG.get("anti-ban", "image_sleep")))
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
                old_exist_file_check = []
                extensions = (self._image_format,) if self._image_format else IMAGE_EXTS
                for ext in extensions:
                    old_exist_file_check.extend(glob.glob(page["file"] + "." + ext))
                if self._is_overwrite or len(old_exist_file_check) == 0:
                    # unknown need 2 args!!!
                    jobs.put(page)

            self._final_total_download = jobs.qsize()
            message = TRSM("Total: %d, need download: %d, skip: %d") % (
                len(page_list),
                self._final_total_download,
                len(page_list) - self._final_total_download,
            )
            self.chapter_trigger.emit(message, self._current_finish_download, self._final_total_download)

            for i in range(int(MY_CONFIG.get("anti-ban", "download_worker"))):
                worker = threading.Thread(target=self.download_single_page_image_from_page, args=(jobs,))
                worker.start()

            jobs.join()

    def download_single_page_image_from_page(self, queue):
        while not queue.empty():
            page = queue.get()
            if self._stop_flag:
                queue.task_done()
                continue

            try:
                html_code = self._web_bot.get_web_content(
                    url=page["url"],
                    ref=page["ref"],
                    code_page=self._code_page,
                    cookie=self._cookies,
                    cancel_check=lambda: self._stop_flag,
                )
                img_url = self.get_single_page_image_from_html(html_code, page["url"])
            except Exception as exc:
                self.stop()
                self.chapter_trigger.emit(TRSM(str(exc)), self._current_finish_download, self._final_total_download)
                queue.task_done()
                continue
            if img_url == "":
                message = TRSM("Download failed: %s (%d/%d)") % (
                    page["file"],
                    self._current_finish_download,
                    self._final_total_download,
                )
                self.chapter_trigger.emit(message, self._current_finish_download, self._final_total_download)
                queue.task_done()
                continue
            ext = self._image_format or self.get_ext(img_url, self._default_image_format)

            if not BY_PASS_DOWNLOAD:
                target_file = page["file"] + "." + ext

                if self._is_overwrite or not os.path.isfile(target_file):
                    tasks = []
                    task = submit_download(self._download_image_file, img_url, target_file, page["ref"], page)
                    tasks.append(task)

                    # wait finish download
                    for future in concurrent.futures.as_completed(tasks):
                        result = None
                        try:
                            result = future.result()
                        except Exception as exc:
                            if isinstance(exc, BrowserVerificationError):
                                self.stop()
                                self.chapter_trigger.emit(
                                    TRSM(str(exc)), self._current_finish_download, self._final_total_download
                                )
                            # todo add more handle
                        else:
                            if result:
                                self._current_finish_download += 1
                                message = TRSM("Saved to: %s (%d/%d)") % (
                                    result,
                                    self._current_finish_download,
                                    self._final_total_download,
                                )
                                self.chapter_trigger.emit(
                                    message, self._current_finish_download, self._final_total_download
                                )
                else:
                    self._current_finish_download += 1
                    message = TRSM("Exist: %s (%d/%d)") % (
                        target_file,
                        self._current_finish_download,
                        self._final_total_download,
                    )
                    self.chapter_trigger.emit(message, self._current_finish_download, self._final_total_download)

                page_sleep = float(MY_CONFIG.get("anti-ban", "image_sleep"))
                time.sleep(page_sleep)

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
