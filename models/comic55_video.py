"""Download the fragmented MP4 supplied by 55comic's authorized video player."""

import base64
import json
import os
import re
import time
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError
from urllib.parse import urlencode, urljoin, urlsplit

import bs4

from models.const import TRSM


class Comic55Video:
    def __init__(self, web_bot, page_url, html_code, cancel_check):
        self.web_bot = web_bot
        self.page_url = page_url
        parsed = urlsplit(page_url)
        self.origin = f"{parsed.scheme}://{parsed.netloc}"
        self.cancel_check = cancel_check
        soup = bs4.BeautifulSoup(html_code or "", "html.parser")
        player = soup.select_one("video#video-playback[data-episode-id][data-protected-player][data-watch-nonce]")
        if player is None:
            raise ValueError(TRSM("55comic: This video is unavailable or requires access from your account."))
        self.episode_id = player["data-episode-id"]
        if not self.episode_id.isdigit() or parsed.path.rstrip("/") != f"/video/play/{self.episode_id}":
            raise self._invalid()
        self.parameters = {"nonce": player["data-watch-nonce"], "player": player["data-protected-player"]}
        self.grant = None
        self.asset = ""
        self.entries = []
        self.key = None
        self.signed_urls = {}

    @staticmethod
    def _invalid():
        return ValueError(TRSM("55comic: The video playback information is invalid or unsupported."))

    def _local_url(self, value):
        if not isinstance(value, str):
            raise self._invalid()
        parsed = urlsplit(urljoin(self.page_url, value))
        if (
            f"{parsed.scheme}://{parsed.netloc}" != self.origin
            or not parsed.path.startswith("/protected-video/")
            or parsed.username
            or parsed.password
        ):
            raise self._invalid()
        return parsed.geturl()

    def _json(self, url, data=None, headers=None):
        response = self.web_bot.get_web_content(
            url=url,
            ref=self.page_url,
            is_json=True,
            headers={"Accept": "application/json", "Origin": self.origin, **(headers or {})},
            data=data,
            raise_errors=True,
            follow_redirects=False,
            cancel_check=self.cancel_check,
        )
        if not isinstance(response, dict):
            raise self._invalid()
        return response

    def _ensure_session(self, force=False):
        if not force and self.grant and float(self.grant.get("expiresAt", 0)) > time.time() * 1000 + 1000:
            return
        try:
            grant = self._json(
                f"{self.origin}/video/playback-session/{self.episode_id}",
                urlencode(self.parameters).encode(),
                {"Content-Type": "application/x-www-form-urlencoded"},
            )
        except HTTPError as error:
            if error.code in (401, 403):
                raise PermissionError(
                    TRSM("55comic: This video is unavailable or requires access from your account.")
                ) from error
            raise
        if not isinstance(grant.get("token"), str) or not grant["token"]:
            raise self._invalid()
        for field in ("manifestUrl", "keyUrl", "mediaUrlsUrl"):
            grant[field] = self._local_url(grant.get(field))
        metadata = self._json(grant["manifestUrl"], headers={"Authorization": "Bearer " + grant["token"]})
        asset = metadata.get("asset", "")
        entries = metadata.get("entries")
        if not isinstance(asset, str) or not re.fullmatch(r"[a-f0-9]{32}", asset) or not isinstance(entries, list):
            raise self._invalid()
        if self.asset and self.asset != asset:
            raise ValueError(TRSM("55comic: The video changed during download. Please try again."))
        if not entries or not all(isinstance(entry, dict) for entry in entries):
            raise self._invalid()
        for index, entry in enumerate(entries):
            if (
                entry.get("sequence") != index
                or entry.get("kind") != (0 if index == 0 else 1)
                or not isinstance(entry.get("name"), str)
                or not re.fullmatch(r"[A-Za-z0-9_.-]+\.xhv", entry["name"])
            ):
                raise self._invalid()
        if len({entry["name"] for entry in entries}) != len(entries):
            raise self._invalid()
        self.grant = grant
        self.asset = asset
        self.entries = entries
        self.signed_urls.clear()

    def _protected_json(self, field, body=None):
        for attempt in range(2):
            self._ensure_session()
            headers = {"Authorization": "Bearer " + self.grant["token"]}
            if body is not None:
                headers["Content-Type"] = "application/json"
            try:
                return self._json(self.grant[field], None if body is None else json.dumps(body).encode(), headers)
            except HTTPError as error:
                if error.code != 401 or attempt:
                    raise
                self._ensure_session(force=True)

    def _signed_url(self, index):
        self._ensure_session()
        name = self.entries[index]["name"]
        cached = self.signed_urls.get(name)
        if cached and cached[1] > time.time() + 1:
            return cached[0]
        names = [entry["name"] for entry in self.entries[index : index + 3]]
        response = self._protected_json("mediaUrlsUrl", {"names": names})
        urls = response.get("urls")
        if not isinstance(urls, list) or len(urls) > len(names):
            raise self._invalid()
        for item in urls:
            parsed = urlsplit(item["url"])
            expires = float(item["expires_at"])
            if (
                item["name"] not in names
                or parsed.scheme != "https"
                or parsed.hostname != "video.mijwpj.cn"
                or parsed.hostname not in self.grant.get("mediaHosts", [])
                or parsed.username
                or parsed.password
                or parsed.port
                or not time.time() < expires <= float(self.grant["expiresAt"]) / 1000 + 1
            ):
                raise self._invalid()
            self.signed_urls[item["name"]] = (item["url"], expires)
        if name not in self.signed_urls:
            raise self._invalid()
        return self.signed_urls[name][0]

    def _fragment(self, index):
        for attempt in range(2):
            url = self._signed_url(index)
            try:
                # Signed storage requests deliberately omit the site's cookies,
                # bearer and Referer, and must never follow redirects.
                data = self.web_bot.get_web_content_raw(
                    url=url,
                    send_cookies=False,
                    follow_redirects=False,
                    allow_browser_verification=False,
                    raise_errors=True,
                    cancel_check=self.cancel_check,
                )
                if not data:
                    raise self._invalid()
                return data
            except HTTPError as error:
                if error.code not in (401, 403) or attempt:
                    raise
                self._ensure_session(force=True)

    def _decode(self, data, entry):
        from cryptography.exceptions import InvalidTag
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        if (
            len(data) < 56
            or data[:4] != b"XHV1"
            or data[4] != 1
            or data[5] != entry["kind"]
            or data[6:8] != b"\x00\x00"
            or data[8:24].hex() != self.asset
            or int.from_bytes(data[24:28], "big") != entry["sequence"]
        ):
            raise self._invalid()
        if self.key is None:
            response = self._protected_json("keyUrl")
            self.key = base64.b64decode(response["key"], validate=True)
        try:
            return AESGCM(self.key).decrypt(data[28:40], data[40:], data[:40])
        except (InvalidTag, ValueError) as error:
            raise ValueError(TRSM("55comic: The video segment could not be decoded.")) from error

    def download(self, target, progress):
        temporary = None
        try:
            self._ensure_session()
            total = len(self.entries)
            progress(0, total)
            with NamedTemporaryFile(dir=target.parent, suffix=".mp4.part", delete=False) as stream:
                temporary = Path(stream.name)
                for index in range(total):
                    if self.cancel_check():
                        return False
                    data = self._decode(self._fragment(index), self.entries[index])
                    if index == 0 and data[4:8] != b"ftyp":
                        raise self._invalid()
                    stream.write(data)
                    progress(index + 1, total)
            if self.cancel_check():
                return False
            # The initialization section followed by its ordered MP4 fragments
            # is a complete fragmented MP4; no transcode or FFmpeg is required.
            os.replace(temporary, target)
            temporary = None
            return True
        finally:
            self.key = None
            self.grant = None
            self.signed_urls.clear()
            if temporary is not None:
                temporary.unlink(missing_ok=True)
