# -*- coding: utf-8 -*-
"""Authentication helpers for protected GNSS archives."""
from __future__ import annotations

import http.cookiejar
import re
import urllib.request
from dataclasses import dataclass
from email.message import Message
from html import unescape
from io import BytesIO


@dataclass(frozen=True)
class EarthdataAuth:
    username: str = ""
    password: str = ""
    enabled: bool = False

    @property
    def is_configured(self) -> bool:
        return self.enabled and bool(self.username and self.password)


def earthdata_from_settings(settings: dict | None) -> EarthdataAuth:
    download = (settings or {}).get("download") or {}
    earthdata = download.get("earthdata") or {}
    return EarthdataAuth(
        username=str(earthdata.get("username") or "").strip(),
        password=str(earthdata.get("password") or ""),
        enabled=bool(earthdata.get("enabled", False)),
    )


def build_earthdata_opener(auth: EarthdataAuth) -> urllib.request.OpenerDirector:
    password_mgr = urllib.request.HTTPPasswordMgrWithDefaultRealm()
    for uri in (
        "https://urs.earthdata.nasa.gov",
        "https://cddis.nasa.gov",
        "https://cddis.nasa.gov/archive",
    ):
        password_mgr.add_password(None, uri, auth.username, auth.password)
    handlers = [
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
        urllib.request.HTTPBasicAuthHandler(password_mgr),
        urllib.request.HTTPDigestAuthHandler(password_mgr),
    ]
    return urllib.request.build_opener(*handlers)


class RequestsResponseAdapter:
    """Small file-like adapter matching the subset of urllib response we use."""

    def __init__(self, response) -> None:
        self.response = response
        self.status = response.status_code
        self.headers = Message()
        for key, value in response.headers.items():
            self.headers[key] = value
        self._buffer = BytesIO(response.content)

    def read(self, size: int = -1) -> bytes:
        return self._buffer.read(size)

    def close(self) -> None:
        self.response.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


class EarthdataRequestsOpener:
    """requests-backed opener for Earthdata/CDDIS redirects."""

    def __init__(self, auth: EarthdataAuth) -> None:
        import requests

        self.session = requests.Session()
        self.session.auth = (auth.username, auth.password)
        self.session.headers.update({"User-Agent": "ISD-GNSS-Downloader/1.0"})

    def open(self, request, timeout: int = 30):
        url = request.full_url if hasattr(request, "full_url") else str(request)
        method = getattr(request, "method", None) or request.get_method()
        headers = dict(getattr(request, "headers", {}) or {})
        response = self.session.request(
            method,
            url,
            headers=headers,
            timeout=timeout,
            allow_redirects=True,
        )
        response = self._complete_earthdata_flow(response, timeout)
        response.raise_for_status()
        return RequestsResponseAdapter(response)

    def _complete_earthdata_flow(self, response, timeout: int):
        if not self._is_html(response):
            return response
        if self._has_login_form(response.text):
            response = self._submit_login_form(response, timeout)
        if self._is_html(response):
            redirect_url = self._extract_redirect_link(response.text)
            if redirect_url:
                response = self.session.get(redirect_url, timeout=timeout, allow_redirects=True)
        return response

    def _submit_login_form(self, response, timeout: int):
        payload = self._extract_login_payload(response.text)
        payload["username"], payload["password"] = self.session.auth
        payload.setdefault("stay_in", "1")
        payload.setdefault("commit", "Log in")
        login_url = "https://urs.earthdata.nasa.gov/login"
        posted = self.session.post(
            login_url,
            data=payload,
            headers={"Referer": response.url},
            timeout=timeout,
            allow_redirects=True,
        )
        if self._is_html(posted):
            redirect_url = self._extract_redirect_link(posted.text)
            if redirect_url:
                return self.session.get(redirect_url, timeout=timeout, allow_redirects=True)
        return posted

    def _extract_login_payload(self, text: str) -> dict[str, str]:
        payload: dict[str, str] = {}
        for match in re.finditer(r"<input[^>]+>", text, flags=re.I):
            tag = match.group(0)
            name_match = re.search(r'name="([^"]+)"', tag, flags=re.I)
            if not name_match:
                continue
            value_match = re.search(r'value="([^"]*)"', tag, flags=re.I)
            payload[name_match.group(1)] = unescape(value_match.group(1)) if value_match else ""
        return payload

    def _extract_redirect_link(self, text: str) -> str:
        match = re.search(r'id="redir_link"[^>]+href="([^"]+)"', text, flags=re.I)
        return unescape(match.group(1)) if match else ""

    def _has_login_form(self, text: str) -> bool:
        return 'id="login"' in text and 'name="username"' in text and 'name="password"' in text

    def _is_html(self, response) -> bool:
        content_type = str(response.headers.get("Content-Type") or "").lower()
        if "text/html" in content_type:
            return True
        return response.content.lstrip().lower().startswith((b"<!doctype html", b"<html"))


def build_earthdata_requests_opener(auth: EarthdataAuth):
    return EarthdataRequestsOpener(auth)
