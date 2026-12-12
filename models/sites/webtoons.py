import html
import re
from urllib.parse import parse_qs, urlencode, urljoin, urlparse

import bs4

from models.const import TRSM
from models.site import Site


class Webtoons(Site):
    URL_MATCH = ["webtoons.com"]
    SEARCH_CONFIG = {
        "name": "WEBTOON (webtoons.com)",
        "path": "/zh-hant/search",
        "keyword_parameter": "keyword",
        "result_selector": "a._card_item[href]",
        "title_selector": ".info_text .title",
        "result_path": r"/zh-hant/[^/]+/[^/]+/list/?",
        "result_query_parameters": ("title_no",),
        "result_query_patterns": {"title_no": r"[1-9]\d*"},
    }

    def __init__(self, web_bot):
        super().__init__(web_bot)
        self._home_url = "https://www.webtoons.com"
        self._site_name = "WEBTOON"
        self._sample_url = [
            "https://www.webtoons.com/zh-hant/fantasy/duzhe/list?title_no=2089",
            "https://www.webtoons.com/zh-hant/fantasy/duzhe/list?title_no=2089&page=2",
            "https://www.webtoons.com/en/action/teenage-mercenary/list?title_no=2677",
        ]
        # change is need
        self._accept_language = "zh-TW,zh;q=0.8,en-US;q=0.5,en;q=0.3"

    def get_search_url(self, keyword, page=1):
        section, number = ("originals", 1) if page == 1 else page
        query = {"keyword": keyword}
        if number > 1:
            query["page"] = number
        return f"{self._home_url}{self.SEARCH_CONFIG['path']}/{section}?{urlencode(query)}"

    def get_search_next_page(self, soup, url, keyword, page, results):
        # The overview truncates both lists. Fetch their full result pages and
        # use a (section, page) marker to visit ORIGINALS and CANVAS in turn.
        section, number = ("originals", 1) if page == 1 else page
        expected_path = urlparse(url).path.rstrip("/")
        for link in soup.select("._pagination [data-url-to], .paginate a[href]"):
            candidate = urljoin(url, link.get("data-url-to") or link.get("href", ""))
            parsed = urlparse(candidate)
            query = parse_qs(parsed.query)
            if (
                results
                and self._is_search_site_url(candidate)
                and parsed.path.rstrip("/") == expected_path
                and query.get("keyword") == [keyword]
                and query.get("page") == [str(number + 1)]
            ):
                return section, number + 1
        return ("canvas", 1) if section == "originals" else None

    def get_book_id_from_url(self, url):
        parsed_query = parse_qs(urlparse(url).query)
        if "title_no" in parsed_query:
            title_no = parse_qs(urlparse(url).query)["title_no"][0]
            return title_no
        return ""

    def get_main_url_from_book_id(self):
        # Search results carry the language and ORIGINALS/CANVAS route. Keep
        # those paths when loading the selected series into Downloader.
        parsed = urlparse(self._main_url)
        if (
            self._is_search_site_url(self._main_url)
            and re.fullmatch(r"/[a-z-]+/[^/]+/[^/]+/list/?", parsed.path)
            and parse_qs(parsed.query).get("title_no") == [self._book_id]
        ):
            return parsed._replace(query=urlencode({"title_no": self._book_id}), fragment="").geturl()
        return self._home_url + "/_/_/_/list?title_no=" + self._book_id

    def get_book_title_from_html(self, html_code):
        bs = bs4.BeautifulSoup(html_code, "html.parser")
        tmp_title = bs.select("div.info h1.subj")
        if tmp_title and len(tmp_title) > 0:
            title = html.unescape(tmp_title[0].text.strip())
            return title
        return "unknown"

    def get_book_author_from_html(self, html_code):
        bs = bs4.BeautifulSoup(html_code, "html.parser")
        tmp_author = bs.select("div.info div.author_area")
        if tmp_author and len(tmp_author) > 0:
            tmp_author = str(tmp_author[0])
            pattern_author = re.compile(r'<div class="author_area">(.*?)<button', re.DOTALL)
            info_author = re.findall(pattern_author, tmp_author)
            if len(info_author) > 0:
                author = info_author[0].replace("\n", " ")
                author = " ".join(author.split())
                author = author.strip()
                author = html.unescape(author)
                return author
        return "unknown"

    def get_book_item_list_from_html(self, html_code, url):
        chapters = []
        initial = bs4.BeautifulSoup(html_code or "", "html.parser")
        if not initial.select_one("#_listUl"):
            return {}
        self.page_progress.emit(self._page_number(initial, url), 0)
        total_pages, cached_pages = self._discover_page_count(initial, url)
        seen_pages = set()
        while not self._stop_flag:
            soup = bs4.BeautifulSoup(html_code, "html.parser")
            current_page = self._page_number(soup, url)
            if current_page in seen_pages:
                break
            seen_pages.add(current_page)
            self.page_progress.emit(current_page, total_pages)
            page_chapters = self._get_chapters_from_page(html_code, url)
            chapters.extend(page_chapters)
            next_page_no, next_page_url = self._get_next_page_url(soup, url)
            if not next_page_url or next_page_no in seen_pages:
                break
            self.page_progress.emit(next_page_no, total_pages)
            html_code = cached_pages.pop(next_page_no, None) or self._get_list_page(next_page_url, url)
            url = next_page_url

        if len(chapters) > 0:
            chapters.reverse()
            return {"chapter": chapters}

        return {}

    @staticmethod
    def _page_number(soup, url):
        current = soup.select_one('.paginate a[aria-current="true"], .paginate a[href="#"]')
        if current and current.get_text(strip=True).isdigit():
            return int(current.get_text(strip=True))
        number = parse_qs(urlparse(url).query).get("page", ["1"])[0]
        return int(number) if number.isdigit() else 1

    def _get_list_page(self, url, ref):
        source = self._web_bot.get_web_content(
            url=url,
            ref=ref,
            code_page=self._code_page,
            cookie=self._cookies,
            cancel_check=lambda: self._stop_flag,
        )
        if not source or not bs4.BeautifulSoup(source, "html.parser").select_one("#_listUl"):
            raise ValueError(TRSM("WEBTOON: Could not load chapter list page: %s") % url)
        return source

    def _discover_page_count(self, soup, url):
        # Pagination exposes groups of ten pages, rather than a total count.
        # Follow the published group links to the final group, caching those
        # pages for the normal parse so no list page is requested twice.
        cached = {}
        seen = {self._page_number(soup, url)}
        total = 0
        while not self._stop_flag:
            total = max(total, self._page_number(soup, url))
            for link in soup.select(".paginate a.pg_page"):
                number = link.get_text(strip=True)
                if number.isdigit():
                    total = max(total, int(number))
            next_group = soup.select_one(".paginate a.pg_next[href]")
            if not next_group or next_group["href"] in ("", "#"):
                return total, cached
            next_url = urljoin(url, next_group["href"])
            number = parse_qs(urlparse(next_url).query).get("page", [""])[0]
            if not number.isdigit() or int(number) in seen:
                return 0, cached
            page = int(number)
            seen.add(page)
            source = self._get_list_page(next_url, url)
            cached[page] = source
            soup = bs4.BeautifulSoup(source, "html.parser")
            url = next_url
        return 0, cached

    def get_image_list_from_html(self, html_code, url):
        bs = bs4.BeautifulSoup(html_code, "html.parser")
        imgs = bs.find("div", {"id": "_imageList"}).find_all("img")
        image_urls = []
        for img in imgs:
            img_url = urljoin(url, img.get("data-url"))
            if "_warning.png" not in img_url:
                image_urls.append({"url": img_url, "ref": url})
        return {"images": image_urls}

    def _get_chapters_from_page(self, html_code, url):
        bs = bs4.BeautifulSoup(html_code, "html.parser")
        chapters = []
        for li in bs.select("#_listUl li"):
            href = li.a.get("href")
            title = li.find("span", {"class": "subj"}).text.strip()
            index = li.find("span", {"class": "tx"}).text.replace("#", "")
            chapter_url = urljoin(url, href)
            chapters.append({"url": chapter_url, "title": title, "index": index, "ref": url})
        return chapters

    def _get_next_page_url(self, soup, url):
        current_page_tag = soup.select_one('.paginate a[aria-current="true"], .paginate a[href="#"]')
        if current_page_tag is None:
            return 0, ""
        next_page_tag = current_page_tag.find_next_sibling("a")
        if next_page_tag:
            href = next_page_tag["href"]
            if href != "" and href != "#":
                page_url = urljoin(url, href)
                page_no = parse_qs(urlparse(page_url).query).get("page", [""])[0]
                if page_no.isdigit():
                    return int(page_no), page_url
        return 0, ""
