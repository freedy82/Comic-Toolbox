import gzip
import hashlib
import html
import ipaddress
import json
import os
import re
import struct
import threading
import time
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen

import bs4
from PIL import Image

from models.const import MY_CONFIG, TRSM
from models.site import Site
from models.webbot import BrowserVerificationError


class Hitomi(Site):
    URL_MATCH = ["hitomi.la"]
    SEARCH_CONFIG = {"name": "Hitomi.la", "path": "/search.html", "page_size": 25}
    GALLERY_PATH = re.compile(
        r"/(?:reader|galleries)/(\d+)\.html$|"
        r"/(?:manga|doujinshi|artistcg|gamecg|imageset|cg)/[^/]+-(\d+)\.html$"
    )

    def __init__(self, web_bot):
        super().__init__(web_bot)
        self._home_url = "https://hitomi.la"
        self._site_name = "Hitomi.la"
        self._sample_url = ["https://hitomi.la/reader/4393824.html"]
        self._default_image_format = "webp"
        self._gallery = None
        self._asset_origin = ""
        self._asset_domain = ""
        self._routing = None
        self._routing_time = 0
        self._routing_lock = threading.Lock()
        self._dns_cache = {}
        self._dns_lock = threading.Lock()
        self._search_query = ""
        self._search_ids = []
        self._search_version = ""
        self._search_nodes = {}

    @classmethod
    def is_url_from_this_site(cls, url):
        parsed = urlsplit(url)
        return parsed.scheme in ("http", "https") and parsed.hostname in ("hitomi.la", "www.hitomi.la")

    def get_book_id_from_url(self, url):
        if self.is_url_from_this_site(url):
            match = self.GALLERY_PATH.fullmatch(urlsplit(url).path)
            if match:
                self._book_id = match.group(1) or match.group(2)
                return self._book_id
        return ""

    def get_main_url_from_book_id(self):
        # Reader URLs work without knowing a gallery's translated title/slug.
        return f"{self._home_url}/reader/{self._book_id}.html"

    def get_search_url(self, keyword, page=1):
        url = self._home_url + "/search.html?" + quote(keyword, safe="")
        return url + (f"#{page}" if page > 1 else "")

    def search(self, keyword, page=1):
        if self._stop_flag:
            return {"results": [], "next_page": None}
        query = keyword.lower().strip()
        url = self.get_search_url(keyword, page)
        if page == 1 or query != self._search_query:
            source = self._web_bot.get_web_content(
                url=self.get_search_url(keyword),
                ref=self._home_url + "/",
                raise_errors=True,
                cancel_check=lambda: self._stop_flag,
            )
            if not source:
                raise ValueError(TRSM("Could not load search results."))
            self._discover_assets(source, url)
            version = self._get_asset(
                f"{self._asset_origin}/galleriesindex/version?_={int(time.time() * 1000)}", url
            ).decode("ascii").strip()
            if not re.fullmatch(r"\d+", version):
                raise ValueError(TRSM("Hitomi: The search index could not be read."))
            self._search_version = version
            self._search_nodes.clear()
            ids, excluded = None, set()
            for term in query.split():
                if self._stop_flag:
                    return {"results": [], "next_page": None}
                negative = term.startswith("-")
                term = term[1:] if negative else term
                if not term:
                    continue
                matches = self._search_term_ids(term.replace("_", " "), url)
                if negative:
                    excluded.update(matches)
                elif ids is None:
                    ids = matches
                else:
                    matching = set(matches)
                    ids = [gallery_id for gallery_id in ids if gallery_id in matching]
            if ids is None:
                ids = self._search_nozomi_ids("index-all", url)
            self._search_ids = list(dict.fromkeys(gallery_id for gallery_id in ids if gallery_id not in excluded))
            self._search_query = query
        size = self.SEARCH_CONFIG["page_size"]
        offset = (page - 1) * size
        results = []
        # The site renders these small search cards, rather than opening each
        # gallery's reader and full page-image metadata during a search.
        for gallery_id in self._search_ids[offset : offset + size]:
            if self._stop_flag:
                break
            try:
                block = self._get_asset(f"{self._asset_origin}/galleryblock/{gallery_id}.html", url)
            except HTTPError as error:
                if error.code in (404, 410):
                    continue
                raise
            soup = bs4.BeautifulSoup(block.decode("utf-8-sig"), "html.parser")
            title = soup.select_one("h1 a, h2 a, h1, h2")
            if title:
                results.append(
                    {
                        "title": self._text(title.get_text(" ", strip=True)),
                        "url": f"{self._home_url}/reader/{gallery_id}.html",
                        "site": self.get_search_name(),
                    }
                )
        following = page + 1 if offset + size < len(self._search_ids) and not self._stop_flag else None
        return {"results": results, "next_page": following}

    def _search_nozomi_ids(self, path, ref):
        data = self._get_asset(f"{self._asset_origin}/n/{quote(path, safe='/:-')}.nozomi", ref)
        if data.startswith(b"\x1f\x8b"):
            data = gzip.decompress(data)
        if len(data) % 4:
            raise ValueError(TRSM("Hitomi: The search index could not be read."))
        return [value[0] for value in struct.iter_unpack(">I", data)]

    def _search_term_ids(self, term, ref):
        if ":" in term:
            namespace, value = term.split(":", 1)
            if namespace in ("female", "male"):
                path = f"tag/{term}-all"
            elif namespace == "language":
                path = f"index-{value}"
            else:
                path = f"{namespace}/{value}-all"
            return self._search_nozomi_ids(path, ref)
        key = hashlib.sha256(term.encode("utf-8")).digest()[:4]
        base = f"{self._asset_origin}/galleriesindex/galleries.{self._search_version}"
        address, visited = 0, set()
        while address not in visited and not self._stop_flag:
            visited.add(address)
            if address not in self._search_nodes:
                data = self._search_range(base + ".index", address, 464, ref)
                self._search_nodes[address] = self._decode_search_node(data)
            keys, records, children = self._search_nodes[address]
            if not keys:
                return []
            slot = len(keys)
            for index, candidate in enumerate(keys):
                common = min(len(key), len(candidate))
                if key[:common] == candidate[:common]:
                    offset, length = records[index]
                    data = self._search_range(base + ".data", offset, length, ref)
                    if len(data) < 4:
                        raise ValueError(TRSM("Hitomi: The search index could not be read."))
                    count = struct.unpack_from(">I", data)[0]
                    if count > 10000000 or len(data) != 4 + count * 4:
                        raise ValueError(TRSM("Hitomi: The search index could not be read."))
                    return [value[0] for value in struct.iter_unpack(">I", data[4:])]
                if key[:common] < candidate[:common]:
                    slot = index
                    break
            else:
                slot = len(keys)
            if not children[slot]:
                return []
            address = children[slot]
        if self._stop_flag:
            return []
        raise ValueError(TRSM("Hitomi: The search index could not be read."))

    def _search_range(self, url, offset, length, ref):
        if offset < 0 or not 0 < length <= 100000000:
            raise ValueError(TRSM("Hitomi: The search index could not be read."))
        data = self._get_asset(url, ref, headers={"Range": f"bytes={offset}-{offset + length - 1}"})
        if len(data) == length:
            return data
        # Some mirrors return the complete object instead of a range response.
        if len(data) >= offset + length:
            return data[offset : offset + length]
        raise ValueError(TRSM("Hitomi: The search index could not be read."))

    @staticmethod
    def _decode_search_node(data):
        position = 0

        def read(fmt):
            nonlocal position
            value = struct.unpack_from(fmt, data, position)[0]
            position += struct.calcsize(fmt)
            return value

        try:
            count = read(">I")
            if count > 16:
                raise ValueError
            keys = []
            for _ in range(count):
                size = read(">I")
                if not 0 < size <= 32 or position + size > len(data):
                    raise ValueError
                keys.append(data[position : position + size])
                position += size
            if read(">I") != count:
                raise ValueError
            records = [(read(">Q"), read(">I")) for _ in range(count)]
            children = [read(">Q") for _ in range(17)]
            return keys, records, children
        except (ValueError, struct.error):
            raise ValueError(TRSM("Hitomi: The search index could not be read.")) from None

    def parse_list(self):
        self._gallery = None
        self._routing = None
        self._book_id = self.get_book_id_from_url(self._main_url)
        if not self._book_id:
            return {"title": "", "author": "", "message": TRSM("Hitomi: Open a gallery or reader URL.")}
        self._main_url = self.get_main_url_from_book_id()
        self._web_bot.set_accept_language(self._accept_language)
        source = self._web_bot.get_web_content(
            url=self._main_url,
            cookie=self._cookies,
            cancel_check=lambda: self._stop_flag,
        )
        if not source:
            raise ValueError(TRSM("Hitomi: The gallery could not be loaded."))
        self.book_title = self.get_book_title_from_html(source)
        self.book_title = "".join(char for char in self.book_title if char.isalnum() or char == " ")
        self.book_author = self.get_book_author_from_html(source)
        result = self.get_book_item_list_from_html(source, self._main_url)
        result.update(title=self.book_title, author=self.book_author)
        return result

    @staticmethod
    def _text(value):
        return " ".join(html.unescape(str(value or "")).split())

    def _discover_assets(self, source, url):
        soup = bs4.BeautifulSoup(source, "html.parser")
        for script in soup.select("script[src]"):
            parsed = urlsplit(urljoin(url, script["src"]))
            if (
                parsed.scheme == "https"
                and parsed.path == "/common.js"
                and parsed.hostname
                and re.fullmatch(r"ltn\.[a-z0-9.-]+", parsed.hostname)
                and not parsed.username
                and not parsed.password
                and parsed.port in (None, 443)
            ):
                self._asset_origin = f"https://{parsed.hostname}"
                self._asset_domain = parsed.hostname.removeprefix("ltn.")
                return
        raise ValueError(TRSM("Hitomi: The reader's image server could not be found."))

    def _load_gallery(self, source, url):
        if self._gallery is not None and str(self._gallery.get("id")) == self._book_id:
            return self._gallery
        self._discover_assets(source, url)
        data = self._get_asset(f"{self._asset_origin}/galleries/{self._book_id}.js", url).decode("utf-8-sig")
        assignment = re.search(r"\b(?:var\s+)?galleryinfo\s*=\s*", data)
        try:
            if not assignment:
                raise ValueError
            gallery, _ = json.JSONDecoder().raw_decode(data, assignment.end())
            if (
                not isinstance(gallery, dict)
                or str(gallery.get("id")) != self._book_id
                or not isinstance(gallery.get("files"), list)
                or not gallery["files"]
                or not (gallery.get("title") or gallery.get("japanese_title"))
            ):
                raise ValueError
        except ValueError:
            raise ValueError(TRSM("Hitomi: The gallery metadata or page list is invalid.")) from None
        self._gallery = gallery
        return gallery

    def get_book_title_from_html(self, html_code):
        gallery = self._load_gallery(html_code, self._main_url)
        return self._text(gallery.get("title") or gallery.get("japanese_title"))

    def get_book_author_from_html(self, html_code):
        gallery = self._load_gallery(html_code, self._main_url)
        return ", ".join(
            self._text(artist["artist"])
            for artist in gallery.get("artists") or []
            if isinstance(artist, dict) and artist.get("artist")
        )

    def get_book_item_list_from_html(self, html_code, url):
        gallery = self._load_gallery(html_code, url)
        return {
            "book": [
                {
                    "title": self._text(gallery.get("title") or gallery.get("japanese_title")),
                    "url": self.get_main_url_from_book_id(),
                    "ref": self._home_url + "/",
                    "index": "1",
                    "is_single": True,
                }
            ]
        }

    @staticmethod
    def _parse_routing(source):
        # gg.js publishes a switch table, a path prefix and the hash suffix
        # rotation. Read those data structures without executing remote JS.
        default = re.search(r"\bvar\s+o\s*=\s*([01])\s*;", source)
        switch = re.search(r"\bswitch\s*\(\s*g\s*\)\s*\{(.*?)\}", source, re.DOTALL)
        base = re.search(r"\bb\s*:\s*['\"](\d+/)['\"]", source)
        rotation = re.search(r"parseInt\(\s*m\[2\]\s*\+\s*m\[1\]\s*,\s*16\s*\)", source)
        if not (default and switch and base and rotation):
            raise ValueError(TRSM("Hitomi: The image server routing format has changed."))
        block = r"((?:\s*case\s+\d+\s*:\s*)+)o\s*=\s*([01])\s*;\s*break\s*;"
        cases = {}
        for match in re.finditer(block, switch.group(1)):
            for number in re.findall(r"case\s+(\d+)", match.group(1)):
                value = int(number)
                if value > 4095:
                    raise ValueError(TRSM("Hitomi: The image server routing format has changed."))
                cases[value] = int(match.group(2))
        if re.sub(block, "", switch.group(1)).strip():
            raise ValueError(TRSM("Hitomi: The image server routing format has changed."))
        return base.group(1), int(default.group(1)), cases

    def _refresh_routing(self, failed_routing=None):
        with self._routing_lock:
            if self._routing is not None:
                if failed_routing is not None and self._routing is not failed_routing:
                    return
                if failed_routing is None and time.monotonic() - self._routing_time < 20 * 60:
                    return
            source = self._get_asset(self._asset_origin + "/gg.js", self.get_main_url_from_book_id())
            self._routing = self._parse_routing(source.decode("utf-8-sig"))
            self._routing_time = time.monotonic()

    def _image_url(self, image_hash, routing):
        number = int(image_hash[-1] + image_hash[-3:-1], 16)
        prefix, default, cases = routing
        server = 1 + cases.get(number, default)
        return f"https://w{server}.{self._asset_domain}/{prefix}{number}/{image_hash}.webp"

    def get_image_list_from_html(self, html_code, url):
        gallery = self._load_gallery(html_code, url)
        self._refresh_routing()
        images = []
        for file in gallery["files"]:
            image_hash = file.get("hash") if isinstance(file, dict) else None
            if not isinstance(image_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", image_hash):
                raise ValueError(TRSM("Hitomi: The gallery metadata or page list is invalid."))
            images.append({"url": self._image_url(image_hash, self._routing), "ref": url, "hitomi_hash": image_hash})
        return {"images": images}

    def _get_asset(self, url, ref, headers=None):
        data = self._web_bot.get_web_content_raw(
            url=url,
            ref=ref,
            headers=headers,
            raise_errors=True,
            allow_browser_verification=False,
            cancel_check=lambda: self._stop_flag,
            send_cookies=False,
            follow_redirects=False,
            dns_resolver=self._resolve_cdn,
        )
        if not data:
            raise ValueError(TRSM("Hitomi: Could not load the image server data: %s") % url)
        return data

    def _resolve_cdn(self, hostname):
        # Only used after the OS resolver fails. Do not alter global DNS or
        # resolve proxy/unrelated hosts through this site-specific fallback.
        if hostname != urlsplit(self._asset_origin).hostname and not re.fullmatch(
            r"w[12]\." + re.escape(self._asset_domain), hostname
        ):
            return []
        with self._dns_lock:
            cached = self._dns_cache.get(hostname)
            if cached and cached[0] > time.monotonic():
                return cached[1]
            request = Request(
                "https://dns.google/resolve?" + urlencode({"name": hostname, "type": "A"}),
                headers={"Accept": "application/dns-json"},
            )
            if self._stop_flag:
                return []
            # urlopen's default HTTPS context verifies the DNS provider too.
            with urlopen(request, timeout=MY_CONFIG.getfloat("general", "timeout")) as response:
                result = json.loads(response.read())
            addresses = []
            ttl = 300
            if result.get("Status") == 0:
                for answer in result.get("Answer", []):
                    if answer.get("type") != 1:
                        continue
                    address = ipaddress.IPv4Address(answer["data"])
                    if address.is_global:
                        addresses.append(str(address))
                        ttl = min(ttl, max(1, int(answer.get("TTL", 60))))
            if not addresses:
                raise ValueError(TRSM("Hitomi: Could not resolve the image server: %s") % hostname)
            self._dns_cache[hostname] = (time.monotonic() + ttl, addresses)
            return addresses

    def download_image(self, image_url, target_file, page_ref, download_info=None):
        temporary = None
        try:
            if self._stop_flag:
                return None
            self._refresh_routing()
            image_hash = download_info["hitomi_hash"]
            for attempt in range(2):
                routing = self._routing
                image_url = self._image_url(image_hash, routing)
                try:
                    data = self._get_asset(image_url, page_ref)
                    break
                except HTTPError as error:
                    if attempt or error.code not in (403, 404):
                        raise
                    # Reuse another worker's refresh instead of making every
                    # queued page reload the same expired routing table.
                    self._refresh_routing(failed_routing=routing)
            if self._stop_flag:
                return None
            target = Path(target_file)
            with NamedTemporaryFile(dir=target.parent, suffix=".webp", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(data)
            with Image.open(temporary) as image:
                if image.format != "WEBP":
                    raise ValueError(TRSM("Hitomi: The server did not return a page image."))
            os.replace(temporary, target)
            delay = self.get_anti_ban_sleep("image_sleep")
            while delay > 0 and not self._stop_flag:
                interval = min(delay, 0.1)
                time.sleep(interval)
                delay -= interval
            return target.as_posix() if not self._stop_flag else None
        except BrowserVerificationError:
            self.stop()
            raise
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
