import base64
import hashlib
import io
import json
import os
import re
import time
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode, urljoin, urlsplit

import bs4
from PIL import Image

from models.comic55_video import Comic55Video
from models.const import MY_CONFIG, TRSM
from models.naming import comic_folder_name
from models.site import Site
from models.webbot import BrowserVerificationError


class Comic55(Site):
    URL_MATCH = ["55comic.com"]
    SEARCH_CONFIG = {
        "name": "55comic.com",
        "path": "/search",
        "keyword_parameter": "keyword",
        "result_selector": ".sp-search-grid a.sp-search-card[href]",
        "title_selector": ".sp-search-card-title",
        "result_path": r"/book/\d+/?",
    }

    def __init__(self, web_bot):
        super().__init__(web_bot)
        self._home_url = "https://www.55comic.com"
        self._site_name = "55comic"
        self._sample_url = ["https://www.55comic.com/book/4483", "https://www.55comic.com/video/detail/1084"]
        self._content_kind = "book"

    @classmethod
    def is_url_from_this_site(cls, url):
        parsed = urlsplit(url)
        return parsed.scheme in ("http", "https") and parsed.hostname in ("55comic.com", "www.55comic.com")

    def get_book_id_from_url(self, url):
        parsed = urlsplit(url)
        match = re.fullmatch(r"/(book|video/detail)/(\d+)/?", parsed.path)
        if self.is_url_from_this_site(url) and match:
            self._home_url = f"https://{parsed.hostname}"
            self._content_kind = "video" if match.group(1) == "video/detail" else "book"
            self._book_id = match.group(2)
            return self._book_id
        return ""

    def get_main_url_from_book_id(self):
        if self._content_kind == "video":
            return f"{self._home_url}/video/detail/{self._book_id}"
        return f"{self._home_url}/book/{self._book_id}"

    def parse_list(self):
        # Site/WebBot handles Cloudflare and shares the verified browser cookies
        # with chapter and image requests, including their Referer headers.
        result = super().parse_list() or {}
        category = "video" if self._content_kind == "video" else "chapter"
        if not result.get(category):
            result.setdefault("title", "")
            result.setdefault("author", "")
            if self._content_kind == "video":
                result["message"] = TRSM(
                    "55comic: No available video episodes were found. Open a video detail URL and complete website verification if requested."
                )
            else:
                result["message"] = TRSM(
                    "55comic: No chapters were found. Open a book URL and complete website verification if requested."
                )
        return result

    def get_book_title_from_html(self, html_code):
        soup = bs4.BeautifulSoup(html_code, "html.parser")
        heading = soup.select_one("h1")
        if heading:
            return " ".join(heading.get_text(" ", strip=True).split())
        meta = soup.select_one('meta[property="og:title"]')
        return " ".join(meta.get("content", "unknown").split()) if meta else "unknown"

    def get_book_author_from_html(self, html_code):
        soup = bs4.BeautifulSoup(html_code, "html.parser")
        author = soup.select_one(".sp-book-author") or soup.select_one("p.author span")
        if not author:
            return "unknown"
        text = " ".join(author.get_text(" ", strip=True).split())
        return re.sub(r"^作者\s*[:：]\s*", "", text) or "unknown"

    def get_book_item_list_from_html(self, html_code, url):
        soup = bs4.BeautifulSoup(html_code, "html.parser")
        if self._content_kind == "video":
            return {"video": self._video_items(soup, url)}
        chapters = []
        seen = set()
        # The current catalogue uses a grid of direct links, without <li> tags.
        # Scope to the catalogue so the separate Start Reading button is excluded.
        links = soup.select(".sp-chapter-grid a.sp-chapter-item[href], #cata_cont_list li a[href]")
        for link in links:
            chapter_url = urljoin(url, link["href"].strip())
            parsed = urlsplit(chapter_url)
            if not self.is_url_from_this_site(chapter_url) or parsed.path.rstrip("/") == urlsplit(url).path.rstrip("/"):
                continue
            chapter_url = parsed._replace(fragment="").geturl()
            if chapter_url in seen:
                continue
            seen.add(chapter_url)
            title = " ".join((link.get("title") or link.get_text(" ", strip=True)).split())
            chapters.append({"title": title, "url": chapter_url, "ref": url, "index": str(len(chapters) + 1)})
        return {"chapter": chapters}

    def _video_items(self, soup, url):
        episodes = []
        seen = set()
        for card in soup.select(".video-episode[data-episode-card]"):
            link = card.select_one('a[href*="/video/play/"]')
            if not link:
                continue
            episode_url = urljoin(url, link["href"])
            parsed = urlsplit(episode_url)
            if not self.is_url_from_this_site(episode_url) or not re.fullmatch(r"/video/play/\d+/?", parsed.path):
                continue
            if parsed.path in seen:
                continue
            seen.add(parsed.path)
            title = card.select_one(".video-episode-title strong") or link
            number = card.get("data-detail-number", "")
            episodes.append(
                {
                    "title": " ".join(title.get_text(" ", strip=True).split()),
                    "url": episode_url,
                    "ref": url,
                    "index": number if number.isdigit() else str(len(episodes) + 1),
                }
            )
        return episodes

    def download_item(self, item, title="", item_type=""):
        if item_type != "video":
            return super().download_item(item, title, item_type)
        self._stop_flag = False
        directory = Path(MY_CONFIG.get("general", "download_folder")) / comic_folder_name(title)
        directory.mkdir(parents=True, exist_ok=True)
        number = item["index"].zfill(int(MY_CONFIG.get("general", "chapter_padding")))
        target = directory / f"video-{number}.mp4"
        if target.is_file() and not self._is_overwrite:
            self.chapter_trigger.emit(TRSM("Skip existing video: %s") % target.as_posix(), 1, 1)
            return directory.as_posix()
        self.chapter_trigger.emit(TRSM("Downloading video: %s") % item["title"], 0, 0)
        self._web_bot.set_accept_language(self._accept_language)
        source = self._web_bot.get_web_content(
            url=item["url"],
            ref=item["ref"],
            code_page=self._code_page,
            cookie=self._cookies,
            cancel_check=lambda: self._stop_flag,
        )
        video = Comic55Video(self._web_bot, item["url"], source, lambda: self._stop_flag)
        if video.download(target, lambda current, total: self.chapter_trigger.emit("", current, total)):
            self.chapter_trigger.emit(TRSM("Saved video to: %s") % target.as_posix(), 1, 1)
        return directory.as_posix()

    def get_image_list_from_html(self, html_code, url):
        if not html_code:
            raise ValueError(TRSM("55comic: The chapter page could not be loaded."))
        soup = bs4.BeautifulSoup(html_code, "html.parser")
        scripts = "\n".join(script.get_text() for script in soup.select("script:not([src])"))
        hosts_match = re.search(
            r"recover_img_url_with_multiple_hosts\s*\(\s*[^,]+,\s*(['\"])(.*?)\1", scripts, re.DOTALL
        )
        hosts = hosts_match.group(2).split(",") if hosts_match else []
        cache_match = re.search(r"\bBMI_CACHE_KEY\s*=\s*(['\"])(.*?)\1", scripts)
        cache_key = cache_match.group(2) if cache_match else date.today().strftime("%Y%m%d")
        images = []
        seen = set()
        # Current readers publish one data-src entry per canvas page. Retain
        # ordinary image support for the older reader, in document order.
        for image in soup.select("div.cropped[data-src], div.comicpage img"):
            for attribute in ("data-original", "data-src", "src"):
                source = image.get(attribute, "").strip()
                if not source:
                    continue
                image_url = urljoin(url, source)
                if not self._is_image_url(image_url):
                    continue
                if image_url not in seen:
                    seen.add(image_url)
                    entry = {"url": image_url, "ref": url}
                    if "cropped" in image.get("class", []):
                        manifest = image.get("data-bmi-manifest", "").strip()
                        if manifest:
                            entry["bmi"] = self._manifest_chunks(manifest, url)
                        else:
                            entry["bmi"] = self._legacy_chunks(image_url, hosts, cache_key)
                    images.append(entry)
                break
        if not images:
            raise ValueError(TRSM("55comic: No comic images were found on the chapter page."))
        return {"images": images}

    @staticmethod
    def _is_image_url(url):
        parsed = urlsplit(url)
        return parsed.scheme in ("http", "https") and bool(parsed.hostname)

    @classmethod
    def _legacy_chunks(cls, image_url, hosts, cache_key):
        parsed = urlsplit(image_url)
        # This is the reader's supported JPEG/legacy variant. Each CDN serves
        # one independently encrypted half; the logical .jpg URL is not a file.
        clean_path = re.sub(r"/break[^/]*/", "/", parsed.path)
        if not re.search(r"\.(?:jpe?g|png|gif|avif|webp)$", clean_path, re.IGNORECASE):
            raise ValueError(TRSM("55comic: Invalid image chunk information."))
        if not hosts:
            hosts = [f"{parsed.scheme}://{parsed.netloc}/break_2"] * 2
        if len(hosts) != 2:
            raise ValueError(TRSM("55comic: Invalid image chunk information."))
        chunks = []
        for index, host in enumerate(hosts):
            host = host.strip().replace("/break_avif", "/break_2")
            if not cls._is_image_url(host):
                raise ValueError(TRSM("55comic: Invalid image chunk information."))
            path = re.sub(r"\.[^/.]+$", f".b_{index}", clean_path)
            chunks.append(urljoin(host.rstrip("/") + "/", path.lstrip("/")) + "?" + urlencode({"v": cache_key}))
        return {"chunks": chunks, "decrypt_after_merge": False}

    @classmethod
    def _manifest_chunks(cls, encoded, page_url):
        # Newer pages may explicitly describe their chunks instead of deriving
        # sibling paths. Use exactly those URLs and their published order.
        try:
            manifest = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
            variants = manifest["variants"]
            variant = variants.get("jpeg") or variants["avif"]
            rendition = next(item for item in variant["renditions"] if item.get("role") == "page")
            if rendition["decoder"] != "monga-v2-encrypt-then-split":
                raise ValueError
            chunks = sorted(rendition["chunks"], key=lambda chunk: chunk["index"])
            if not chunks:
                raise ValueError
            urls = []
            for index, chunk in enumerate(chunks):
                if chunk["index"] != index or chunk["count"] != len(chunks):
                    raise ValueError
                chunk_url = urljoin(page_url, chunk["url"])
                if not cls._is_image_url(chunk_url):
                    raise ValueError
                urls.append(chunk_url)
            return {"chunks": urls, "decrypt_after_merge": True}
        except (ValueError, KeyError, TypeError, StopIteration) as error:
            raise ValueError(TRSM("55comic: Invalid image chunk information.")) from error

    @staticmethod
    def _decrypt_chunk(data):
        try:
            from cryptography.hazmat.primitives import padding
            from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        except ImportError as error:
            raise RuntimeError(
                TRSM("55comic: Install the updated requirements.txt packages to decode reader images.")
            ) from error
        # Fixed compatibility parameters published by the site's own reader.
        decryptor = Cipher(algorithms.AES(b"aaaaaaaaaaaaaaaa"), modes.CBC(b"0123456789aaaaaa")).decryptor()
        plaintext = decryptor.update(data) + decryptor.finalize()
        unpadder = padding.PKCS7(128).unpadder()
        return unpadder.update(plaintext) + unpadder.finalize()

    @staticmethod
    def _restore_page(data):
        # The decrypted first bytes contain reconstruction metadata in place
        # of the image signature. Read it before restoring the file header.
        signatures = {
            0: b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01",
            3: b"GIF89a",
            4: b"\x00\x00\x00\x20ftypavif",
        }
        if len(data) < 12 or data[0] not in signatures or data[1] != 0:
            raise ValueError(TRSM("55comic: The image data could not be decoded."))
        book_id = int.from_bytes(data[2:4], "big")
        page_number = int.from_bytes(data[4:8], "big")
        signature = signatures[data[0]]
        restored_data = signature + data[len(signature) :]
        digest = hashlib.md5(f"{book_id}{page_number}".encode("ascii")).hexdigest()
        strips = 44 + 4 * (ord(digest[-1]) % 10)
        with Image.open(io.BytesIO(restored_data)) as source:
            with source.convert("RGB") as image:
                width, height = image.size
                restored = Image.new("RGB", image.size)
                restored.format = source.format
                ordinary_height, remainder = divmod(height, strips)
                # The bottom source strip has the extra rows. It becomes the
                # first destination strip; all other strips follow in reverse.
                for index in range(strips):
                    source_y = height - ordinary_height * (index + 1) - remainder
                    destination_y = ordinary_height * index + (remainder if index else 0)
                    strip_height = ordinary_height + (remainder if index == 0 else 0)
                    if strip_height:
                        with image.crop((0, source_y, width, source_y + strip_height)) as strip:
                            restored.paste(strip, (0, destination_y))
                return restored

    def download_image(self, image_url, target_file, page_ref, download_info=None):
        bmi = (download_info or {}).get("bmi")
        if not bmi:
            return super().download_image(image_url, target_file, page_ref, download_info)
        if self._stop_flag:
            return None
        temporary = None
        try:
            parts = []
            for chunk_url in bmi["chunks"]:
                if self._stop_flag:
                    return None
                # WebBot opens verification only after detecting a challenge.
                # Ordinary chunk downloads reuse its cookie jar and user agent.
                data = self._web_bot.get_web_content_raw(
                    url=chunk_url,
                    ref=page_ref,
                    cookie=self._cookies,
                    cancel_check=lambda: self._stop_flag,
                )
                if not data:
                    raise ValueError(TRSM("The image request returned no data."))
                parts.append(data if bmi["decrypt_after_merge"] else self._decrypt_chunk(data))
            data = b"".join(parts)
            if bmi["decrypt_after_merge"]:
                data = self._decrypt_chunk(data)
            target = Path(target_file)
            with self._restore_page(data) as restored:
                with NamedTemporaryFile(dir=target.parent, suffix=target.suffix, delete=False) as stream:
                    temporary = Path(stream.name)
                if self._image_format:
                    self._save_forced_image(restored, temporary)
                else:
                    restored.save(temporary, format=restored.format, quality=95, subsampling=0)
            if self._stop_flag:
                return None
            os.replace(temporary, target)
            temporary = None
            delay = self.get_anti_ban_sleep("image_sleep")
            if delay > 0:
                time.sleep(delay)
            return target.as_posix()
        except BrowserVerificationError:
            self.stop()
            raise
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
