import json
import re
import unicodedata
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

import bs4

from models.const import TRSM
from models.site import Site


class ItsACG(Site):
    URL_MATCH = ["itsacg.com"]
    BYPASS_ANTI_BAN_SLEEP = True
    DOWNLOAD_WORKER_OVERRIDE = 30
    SEARCH_CONFIG = {
        "name": "ITsACG (itsacg.com)",
        "path": "/plugin.php",
        "keyword_parameter": "keyword",
        "parameters": {"id": "jameson_manhua", "a": "search", "c": "index", "order_by": "addtime"},
        "pagination_parameters": {"id": "jameson_manhua", "a": "search"},
        "page_parameter": "page",
        "result_selector": "#jameson_manhua .uk-card p a[href]",
        "result_path": r"/plugin\.php",
        "result_query_parameters": ("id", "c", "a", "kuid"),
        "result_query_values": {"id": "jameson_manhua", "a": "bofang"},
        "result_query_patterns": {"kuid": r"[1-9]\d*"},
    }
    _SEARCH_PARAMETERS = {"search": "keyword", "search_tags": "tag_name"}

    def __init__(self, web_bot):
        super().__init__(web_bot)
        self._home_url = "https://www.itsacg.com"
        self._site_name = "ITsACG"
        self._sample_url = [
            self._home_url + "/plugin.php?id=jameson_manhua&c=index&a=bofang&kuid=478149",
            self._home_url + "/plugin.php?id=jameson_manhua&a=read&zjid=478149&nopage=1",
            self._home_url + "/plugin.php?" + urlencode(
                {"id": "jameson_manhua", "a": "search", "c": "index", "keyword": "下班後的秘密關係"}
            ),
            self._home_url + "/plugin.php?" + urlencode(
                {"id": "jameson_manhua", "a": "search_tags", "tag_name": "疫情期間的家教生活"}
            ),
        ]
        self._input_is_reader = False
        self._search_action = ""
        self._search_keyword = ""
        self._image_source = ""

    @classmethod
    def is_url_from_this_site(cls, url):
        parsed = urlsplit(url)
        return parsed.scheme in ("http", "https") and parsed.hostname in ("itsacg.com", "www.itsacg.com")

    @classmethod
    def _page_query(cls, url):
        if not cls.is_url_from_this_site(url) or urlsplit(url).path != "/plugin.php":
            return {}
        query = parse_qs(urlsplit(url).query)
        if query.get("id") != ["jameson_manhua"]:
            return {}
        return {key: values[0] for key, values in query.items() if len(values) == 1}

    def get_book_id_from_url(self, url):
        query = self._page_query(url)
        action = query.get("a")
        self._search_action = ""
        self._search_keyword = ""
        self._input_is_reader = False
        self._image_source = ""
        if action in self._SEARCH_PARAMETERS:
            self._search_action = action
            value = query.get(self._SEARCH_PARAMETERS[action], "")
            self._search_keyword = " ".join(value.split()) if action == "search" else value.strip()
            if self._search_keyword:
                self._book_id = action + ":" + self._search_keyword
                return self._book_id
            return ""
        book_id = query.get("zjid" if action == "read" else "kuid", "")
        if action not in ("bofang", "read") or not re.fullmatch(r"[1-9]\d*", book_id):
            return ""
        self._book_id = book_id
        self._input_is_reader = action == "read"
        self._image_source = query.get("newimgsrc", "") if query.get("newimgsrc") in ("0", "1") else ""
        return book_id

    def _gallery_url(self, book_id):
        return self._home_url + "/plugin.php?" + urlencode(
            {"id": "jameson_manhua", "c": "index", "a": "bofang", "kuid": book_id}
        )

    def _reader_url(self, chapter_id, source_url=""):
        query = {"id": "jameson_manhua", "a": "read", "zjid": chapter_id, "nopage": "1"}
        source = self._page_query(source_url).get("newimgsrc", self._image_source)
        if source in ("0", "1"):
            query["newimgsrc"] = source
        return self._home_url + "/plugin.php?" + urlencode(query)

    def get_main_url_from_book_id(self):
        if self._search_keyword:
            return self._search_url()
        return self._reader_url(self._book_id) if self._input_is_reader else self._gallery_url(self._book_id)

    def _search_url(self, page=1):
        query = {
            "id": "jameson_manhua",
            "a": self._search_action,
            "c": "index",
            self._SEARCH_PARAMETERS[self._search_action]: self._search_keyword,
        }
        if self._search_action == "search":
            query["order_by"] = "addtime"
        if page > 1:
            query["page"] = str(page)
        return self._home_url + "/plugin.php?" + urlencode(query)

    def _get_page(self, url, ref=""):
        return self._web_bot.get_web_content(
            url=url,
            ref=ref,
            cookie=self._cookies,
            code_page=self._code_page,
            cancel_check=lambda: self._stop_flag,
        )

    def parse_list(self):
        self._book_id = self.get_book_id_from_url(self._main_url)
        if not self._book_id:
            return {"title": "", "author": "", "message": TRSM("ITsACG: Open a gallery, reader or search URL.")}
        self._main_url = self.get_main_url_from_book_id()
        self._web_bot.set_accept_language(self._accept_language)
        source = self._get_page(self._main_url)
        if not source:
            raise ValueError(TRSM("ITsACG: The gallery could not be loaded."))
        if self._search_keyword:
            self.book_title = "".join(char for char in self._search_keyword if char.isalnum() or char == " ")
            self.book_author = ""
            result = self._parse_search_list(source, self._main_url)
            result.update(title=self.book_title, author=self.book_author)
            if not any(result.get(kind) for kind in ("chapter", "uncensored_chapter")) and not self._stop_flag:
                result["message"] = TRSM("ITsACG: No readable chapters were found. Check that this gallery is accessible.")
            return result
        if self._input_is_reader:
            # A chapter ID need not be its parent book ID. Follow the reader's
            # own catalogue link rather than treating that chapter as a book.
            soup = bs4.BeautifulSoup(source, "html.parser")
            for link in soup.select("#jameson_manhua .uk-breadcrumb a[href]"):
                query = self._page_query(urljoin(self._main_url, link["href"]))
                book_id = query.get("kuid", "")
                if query.get("a") != "bofang" or not re.fullmatch(r"[1-9]\d*", book_id):
                    continue
                reader_url = self._main_url
                self._book_id = book_id
                self._input_is_reader = False
                self._main_url = self._gallery_url(book_id)
                source = self._get_page(self._main_url, reader_url)
                if not source:
                    raise ValueError(TRSM("ITsACG: The gallery could not be loaded."))
                break
        self.book_title = self.get_book_title_from_html(source)
        self.book_title = "".join(char for char in self.book_title if char.isalnum() or char == " ")
        self.book_author = self.get_book_author_from_html(source)
        result = self.get_book_item_list_from_html(source, self._main_url)
        result.update(title=self.book_title, author=self.book_author)
        if not any(result.get(kind) for kind in ("book", "chapter", "uncensored_chapter")):
            result["message"] = TRSM("ITsACG: No readable chapters were found. Check that this gallery is accessible.")
        return result

    def get_book_title_from_html(self, html_code):
        soup = bs4.BeautifulSoup(html_code or "", "html.parser")
        original = soup.select_one(".bofangwrap [data-kuname]")
        if original and original.get("data-kuname", "").strip():
            return " ".join(original["data-kuname"].split())
        heading = soup.select_one(".bofangwrap h3")
        if heading:
            return " ".join(heading.get_text(" ", strip=True).split())
        for link in soup.select("#jameson_manhua .uk-breadcrumb a[href]"):
            query = self._page_query(urljoin(self._home_url, link["href"]))
            if query.get("a") == "bofang":
                return " ".join(link.get_text(" ", strip=True).split())
        if soup.title:
            return " ".join(soup.title.get_text(" ", strip=True).split(" - ITsACG", 1)[0].split("__", 1)[0].split())
        return "unknown"

    def get_book_author_from_html(self, html_code):
        # The green labels mix authors with descriptive tags. Use the credited
        # leading title brackets instead of reporting every tag as an author.
        match = re.match(r"^[\[【]([^\]】]+)[\]】]", self.get_book_title_from_html(html_code))
        return match.group(1).strip() if match else ""

    @staticmethod
    def _is_uncensored(title):
        return bool(re.search(r"[無无]\s*修\s*正", unicodedata.normalize("NFKC", title)))

    @staticmethod
    def _title_sort_key(item):
        title = unicodedata.normalize("NFKC", item["title"]).casefold()
        return tuple((0, int(part)) if part.isdigit() else (1, part) for part in re.split(r"(\d+)", title))

    @classmethod
    def _uncensored_folder(cls, title):
        if not cls._is_uncensored(title):
            title += " 無修正"
        return "".join(char for char in title if char.isalnum() or char == " ").strip()

    @classmethod
    def _sort_groups(cls, groups):
        result = {}
        for kind, items in groups.items():
            if not items:
                continue
            items.sort(key=cls._title_sort_key)
            for index, item in enumerate(items, start=1):
                item["index"] = str(index)
            result[kind] = items
        return result

    def _search_entries(self, source, url):
        entries = {}
        pending = {}
        seen_pages = set()
        total_pages = 1
        while not self._stop_flag:
            soup = bs4.BeautifulSoup(source, "html.parser")
            current = int(self._page_query(url).get("page", "1"))
            seen_pages.add(current)
            links = soup.select("#jameson_manhua .uk-card p a[href]")
            found = False
            for link in links:
                gallery_url = urljoin(url, link["href"])
                query = self._page_query(gallery_url)
                gallery_id = query.get("kuid", "")
                if query.get("a") != "bofang" or not re.fullmatch(r"[1-9]\d*", gallery_id):
                    continue
                title = " ".join((link.get("title") or link.get_text(" ", strip=True)).split())
                if not title:
                    continue
                found = True
                entries.setdefault(gallery_id, {"title": title, "url": self._gallery_url(gallery_id), "ref": url})
            if not found and (current > 1 or entries):
                raise ValueError(TRSM("ITsACG: Could not load search results page: %s") % url)
            pagination = soup.select_one("#jameson_manhua .pg")
            if pagination:
                for label in pagination.select("span[title]"):
                    count = re.search(r"(?:共\s*)?(\d+)\s*[頁页]", label.get("title", ""))
                    if count:
                        total_pages = max(total_pages, int(count.group(1)))
                for link in pagination.select("a[href]"):
                    candidate = urljoin(url, link["href"])
                    query = self._page_query(candidate)
                    page = query.get("page", "1")
                    if (
                        query.get("a") == self._search_action
                        and query.get(self._SEARCH_PARAMETERS[self._search_action]) == self._search_keyword
                        and re.fullmatch(r"[1-9]\d*", page)
                    ):
                        total_pages = max(total_pages, int(page))
                # Discuz may show only a sliding window of page links. The
                # advertised total and page parameter cover the hidden pages.
                for page in range(1, total_pages + 1):
                    if page not in seen_pages:
                        pending.setdefault(page, self._search_url(page))
            self.page_progress.emit(current, total_pages)
            if not pending:
                break
            page = min(pending)
            next_url = pending.pop(page)
            if self._stop_flag:
                break
            self.page_progress.emit(page, total_pages)
            source = self._get_page(next_url, url)
            if not source:
                raise ValueError(TRSM("ITsACG: Could not load search results page: %s") % next_url)
            url = next_url
        return sorted(entries.values(), key=self._title_sort_key)

    def _parse_search_list(self, source, url):
        groups = {"chapter": [], "uncensored_chapter": []}
        # Search cards already contain the titles and version markers needed
        # for listing, filtering and sorting. Resolve readers only on download.
        for gallery in self._search_entries(source, url):
            if self._stop_flag:
                break
            item = dict(gallery, is_single=False)
            uncensored = self._is_uncensored(item["title"])
            kind = "uncensored_chapter" if uncensored else "chapter"
            if uncensored:
                item["folder_title"] = self._uncensored_folder(self.book_title)
            groups[kind].append(item)
        return self._sort_groups(groups)

    def get_book_item_list_from_html(self, html_code, url):
        soup = bs4.BeautifulSoup(html_code or "", "html.parser")
        links = soup.select("#jameson_manhua .muludiv a[href]")
        if not links:
            links = soup.select(".bofangwrap a[href]")
        chapters = []
        seen = set()
        for link in links:
            chapter_url = urljoin(url, link["href"])
            query = self._page_query(chapter_url)
            chapter_id = query.get("zjid", "")
            if (
                query.get("a") != "read"
                or not re.fullmatch(r"[1-9]\d*", chapter_id)
                or chapter_id in seen
            ):
                continue
            seen.add(chapter_id)
            chapters.append(
                {
                    "title": " ".join(link.get_text(" ", strip=True).split()),
                    "url": self._reader_url(chapter_id, chapter_url),
                    "ref": url,
                    "index": str(len(chapters) + 1),
                }
            )
        if not chapters and self._input_is_reader and (soup.select_one("#img_list") or self._script_images(soup)):
            chapters = [{"title": "", "url": self._reader_url(self._book_id, url), "ref": url, "index": "1"}]
        gallery_title = self.get_book_title_from_html(html_code)
        if len(chapters) == 1:
            chapters[0].update(title=gallery_title, is_single=True)
            if not self._is_uncensored(gallery_title):
                return {"book": chapters}
        groups = {"chapter": [], "uncensored_chapter": []}
        for item in chapters:
            uncensored = self._is_uncensored(gallery_title) or self._is_uncensored(item["title"])
            kind = "uncensored_chapter" if uncensored else "chapter"
            if uncensored:
                item["folder_title"] = self._uncensored_folder(gallery_title)
            groups[kind].append(item)
        return self._sort_groups(groups)

    @staticmethod
    def _script_images(soup):
        # The reader creates its <img> tags with JavaScript, but the complete
        # ordered list is JSON data in the original page. Do not execute JS.
        for script in soup.find_all("script", src=False):
            source = script.get_text()
            match = re.search(r"\b(?:let|const|var)\s+urls\s*=\s*(?=\[)", source)
            if match:
                try:
                    values, _ = json.JSONDecoder().raw_decode(source, match.end())
                except ValueError:
                    continue
                if isinstance(values, list) and values and all(isinstance(value, str) for value in values):
                    return values
        return []

    @staticmethod
    def _image_url(value, base):
        if not isinstance(value, str) or not value.strip():
            return ""
        parsed = urlsplit(urljoin(base, value.strip()))
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
            return ""
        return parsed._replace(fragment="").geturl()

    def get_image_list_from_html(self, html_code, url):
        query = self._page_query(url)
        if query.get("a") == "bofang" and re.fullmatch(r"[1-9]\d*", query.get("kuid", "")):
            if not html_code:
                raise ValueError(TRSM("ITsACG: The gallery could not be loaded."))
            gallery_title = self.get_book_title_from_html(html_code)
            catalogue = self.get_book_item_list_from_html(html_code, url)
            kinds = ("uncensored_chapter",) if self._is_uncensored(gallery_title) else ("book", "chapter")
            chapters = [item for kind in kinds for item in catalogue.get(kind, [])]
            if not chapters:
                raise ValueError(TRSM("ITsACG: Could not load the chapter list for %s.") % gallery_title)
            images = []
            for chapter in sorted(chapters, key=self._title_sort_key):
                if self._stop_flag:
                    break
                source = self._get_page(chapter["url"], url)
                images.extend(self.get_image_list_from_html(source, chapter["url"])["images"])
            return {"images": images}
        chapter_id = query.get("zjid", "")
        if query.get("a") != "read" or not re.fullmatch(r"[1-9]\d*", chapter_id):
            raise ValueError(TRSM("ITsACG: The reader page could not be loaded."))
        reader_url = self._reader_url(chapter_id, url)
        if query.get("nopage") != "1":
            html_code = self._get_page(reader_url, url)
        if not html_code:
            raise ValueError(TRSM("ITsACG: The reader page could not be loaded."))
        soup = bs4.BeautifulSoup(html_code, "html.parser")
        sources = self._script_images(soup)
        if not sources:
            for image in soup.select("#img_list img"):
                value = next(
                    (
                        image.get(attribute)
                        for attribute in ("data-original", "data-src", "data-lazy", "src")
                        if self._image_url(image.get(attribute), reader_url)
                    ),
                    "",
                )
                sources.append(value)
        images = []
        for value in sources:
            image_url = self._image_url(value, reader_url)
            if not image_url:
                raise ValueError(TRSM("ITsACG: No complete image list was found on the reader page."))
            # Keep the published order, extensions and signed query strings.
            images.append({"url": image_url, "ref": reader_url})
        count = re.search(r"本章\s*(\d+)\s*[图圖]", soup.get_text(" ", strip=True))
        if not images or (count and len(images) != int(count.group(1))):
            raise ValueError(TRSM("ITsACG: No complete image list was found on the reader page."))
        return {"images": images}
