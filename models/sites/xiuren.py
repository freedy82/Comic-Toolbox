import re
from urllib.parse import quote, unquote, urljoin, urlsplit

import bs4

from models.const import TRSM
from models.site import Site


class Xiuren(Site):
    URL_MATCH = ["xiuren.org"]
    SEARCH_CONFIG = {
        "name": "Xiuren (xiuren.org)",
        "result_selector": ".loop .content > a[href]",
        "result_path": r"/[^/]+\.html",
    }
    IMAGE_PATH = re.compile(r"\.(?:jpe?g|png|webp|gif|avif|bmp)$", re.IGNORECASE)

    def __init__(self, web_bot):
        super().__init__(web_bot)
        self._home_url = "http://www.xiuren.org"
        self._site_name = "Xiuren (秀人网)"
        self._sample_url = [
            "http://www.xiuren.org/XiuRen-N02628.html",
            "http://www.xiuren.org/tag/%E9%A5%B1%E6%BB%A1.html",
        ]
        self._is_listing = False

    def get_search_url(self, keyword, page=1):
        suffix = f"-{page}" if page > 1 else ""
        return f"{self._home_url}/tag/{quote(keyword, safe='')}{suffix}.html"

    def get_search_result_url(self, candidate):
        return super().get_search_result_url(candidate) if self._is_album_url(candidate) else ""

    def get_search_next_page(self, soup, url, keyword, page, results):
        if results:
            next_path = unquote(urlsplit(self.get_search_url(keyword, page + 1)).path)
            for link in soup.select("#page a[href], .page a[href], a[rel='next'][href]"):
                candidate = urljoin(url, link["href"])
                if self._is_search_site_url(candidate) and unquote(urlsplit(candidate).path) == next_path:
                    return page + 1
        return None

    @classmethod
    def is_url_from_this_site(cls, url):
        parsed = urlsplit(url)
        return parsed.scheme in ("http", "https") and parsed.hostname in ("xiuren.org", "www.xiuren.org")

    def get_book_id_from_url(self, url):
        parsed = urlsplit(url)
        path = unquote(parsed.path)
        if not self.is_url_from_this_site(url):
            return ""
        self._is_listing = bool(re.fullmatch(r"/(?:tag|category)/[^/]+\.html", path))
        if self._is_listing or self._is_album_url(url):
            self._home_url = f"{parsed.scheme}://{parsed.hostname}"
            self._book_id = path[1:-5]
            return self._book_id
        return ""

    def get_main_url_from_book_id(self):
        return f"{self._home_url}/{quote(self._book_id, safe='/-_.~')}.html"

    def parse_list(self):
        result = super().parse_list() or {}
        if not result.get("book"):
            result.setdefault("title", "")
            result.setdefault("author", "")
            result["message"] = TRSM(
                "Xiuren: No albums were found. Open an album, tag or category URL and complete website verification if requested."
            )
        return result

    def get_book_title_from_html(self, html_code):
        soup = bs4.BeautifulSoup(html_code, "html.parser")
        heading = soup.select_one(".title h1") or soup.select_one("h1")
        if heading:
            return " ".join(heading.get_text(" ", strip=True).split())
        if soup.title:
            return " ".join(soup.title.get_text(" ", strip=True).split(" - 秀人网", 1)[0].split())
        return "unknown"

    def get_book_author_from_html(self, html_code):
        # The date block contains categories, model names and descriptive tags,
        # rather than a credited author field.
        return ""

    @classmethod
    def _is_album_url(cls, url):
        if not cls.is_url_from_this_site(url):
            return False
        match = re.fullmatch(r"/([^/]+)\.html", unquote(urlsplit(url).path))
        if not match:
            return False
        slug = match.group(1).lower()
        return slug not in ("archives", "guestbook", "index") and not (
            slug.endswith("-download") or re.fullmatch(r"page-\d+", slug)
        )

    @staticmethod
    def _album_item(title, url, ref, index):
        title = " ".join(title.split())
        folder_title = "".join(character for character in title if character.isalnum() or character == " ").strip()
        return {
            "title": title,
            "folder_title": folder_title or unquote(urlsplit(url).path)[1:-5],
            "url": url,
            "ref": ref,
            "index": str(index),
            "is_single": True,
        }

    def get_book_item_list_from_html(self, html_code, url):
        soup = bs4.BeautifulSoup(html_code, "html.parser")
        if not self._is_listing:
            if not self._image_links(soup, url):
                return {"book": []}
            return {"book": [self._album_item(self.get_book_title_from_html(html_code), url, url, 1)]}

        albums = []
        seen_albums = set()
        seen_pages = set()
        root_path = re.sub(r"-\d+(?=\.html$)", "", unquote(urlsplit(url).path))
        page_url = url
        while not self._stop_flag:
            seen_pages.add(unquote(urlsplit(page_url).path))
            current, total = self._listing_progress(soup, page_url)
            self.page_progress.emit(current, total)
            for card in soup.select(".loop"):
                link = card.select_one("a[href]")
                if not link:
                    continue
                album_url = urljoin(page_url, link["href"])
                if not self._is_album_url(album_url):
                    continue
                parsed = urlsplit(album_url)
                key = unquote(parsed.path)
                if key in seen_albums:
                    continue
                seen_albums.add(key)
                album_url = parsed._replace(fragment="").geturl()
                image = link.find("img")
                title = link.get("title") or (image.get("alt") if image else "") or key[1:-5]
                albums.append(self._album_item(title, album_url, page_url, len(albums) + 1))

            next_url = self._next_listing_page(soup, page_url, root_path, seen_pages)
            if not next_url:
                break
            next_page, _ = self._listing_progress(None, next_url)
            self.page_progress.emit(next_page, total)
            source = self._web_bot.get_web_content(
                url=next_url,
                ref=page_url,
                cookie=self._cookies,
                code_page=self._code_page,
                cancel_check=lambda: self._stop_flag,
            )
            if not source:
                raise ValueError(TRSM("Xiuren: Could not load album list page: %s") % next_url)
            soup = bs4.BeautifulSoup(source, "html.parser")
            if not soup.select_one(".loop"):
                raise ValueError(TRSM("Xiuren: Could not load album list page: %s") % next_url)
            page_url = next_url
        return {"book": albums}

    @staticmethod
    def _listing_progress(soup, url):
        if soup is not None:
            info = soup.select_one("#page .info, .page .info")
            if info:
                match = re.search(r"(\d+)\s*/\s*(\d+)", info.get_text(" ", strip=True))
                if match:
                    return int(match.group(1)), int(match.group(2))
        match = re.search(r"-(\d+)\.html$", unquote(urlsplit(url).path))
        current = int(match.group(1)) if match else 1
        return current, 0

    @classmethod
    def _next_listing_page(cls, soup, url, root_path, seen):
        match = re.search(r"-(\d+)\.html$", unquote(urlsplit(url).path))
        current_page = int(match.group(1)) if match else 1
        candidates = []
        pattern = re.compile(re.escape(root_path[:-5]) + r"(?:-(\d+))?\.html")
        for link in soup.select("#page a[href], .page a[href], a[rel='next'][href]"):
            candidate = urljoin(url, link["href"])
            path = unquote(urlsplit(candidate).path)
            match = pattern.fullmatch(path)
            if not cls.is_url_from_this_site(candidate) or not match or path in seen:
                continue
            number = int(match.group(1) or 1)
            if number > current_page:
                candidates.append((number, candidate))
        return min(candidates)[1] if candidates else ""

    @classmethod
    def _image_url(cls, source, base):
        if not isinstance(source, str) or not source.strip():
            return ""
        parsed = urlsplit(urljoin(base, source.strip()))
        path = unquote(parsed.path)
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or not cls.IMAGE_PATH.search(path)
            or "/thum/" in path.lower()
            or path.rsplit("/", 1)[-1].lower().startswith("thum-")
        ):
            return ""
        return parsed._replace(fragment="").geturl()

    @classmethod
    def _image_links(cls, soup, url):
        images = []
        seen = set()
        # The gallery links point at full-size files; img.src is a Thum preview.
        # A separate lead photo is a cover preview, outside this numbered set.
        gallery = soup.select(".post .photoThum a[href]")
        anchors = gallery or soup.select(".post a[href]")
        for link in anchors:
            if not link.find("img"):
                continue
            source = cls._image_url(link["href"], url)
            if source and source not in seen:
                seen.add(source)
                images.append({"url": source, "ref": url})
        if not images:
            for image in soup.select(".post img"):
                for attribute in ("data-original", "data-src", "src"):
                    source = cls._image_url(image.get(attribute), url)
                    if source:
                        if source not in seen:
                            seen.add(source)
                            images.append({"url": source, "ref": url})
                        break
        return images

    def get_image_list_from_html(self, html_code, url):
        if not html_code:
            raise ValueError(TRSM("Xiuren: The album page could not be loaded."))
        soup = bs4.BeautifulSoup(html_code, "html.parser")
        images = self._image_links(soup, url)
        if not images:
            raise ValueError(TRSM("Xiuren: No full-size images were found on the album page."))
        return {"images": images}
