"""Downloading web pages, using Python's built-in urllib.

Every request carries the tool's own user agent, so site owners can see
who is visiting. Redirects are NOT followed here: the PoliteFetcher
(fetcher.py) follows them one step at a time, so it can check robots.txt
and the never-visit list for every address on the way.
"""

from __future__ import annotations

import http.client
import re
import socket
import ssl
import urllib.error
import urllib.request
import zlib
from dataclasses import dataclass, field
from typing import Dict, Tuple

try:  # Python 3.8+
    from typing import Protocol
except ImportError:  # pragma: no cover
    Protocol = object  # type: ignore


@dataclass
class HttpResponse:
    """A web server's answer, or the reason there was none."""

    url: str
    status: int = 0
    headers: Dict[str, str] = field(default_factory=dict)  # names in lower case
    body: bytes = b""
    error: str = ""  # set when no answer arrived (timeout, bad certificate...)
    error_kind: str = ""  # "ssl", "timeout", "dns", "refused" or "other"

    def header(self, name: str) -> str:
        return self.headers.get(name.lower(), "")

    @property
    def content_type(self) -> str:
        return self.header("content-type").split(";")[0].strip().lower()

    @property
    def charset(self) -> str:
        match = re.search(r"charset\s*=\s*[\"']?([A-Za-z0-9_.:\-]+)", self.header("content-type"), re.I)
        return match.group(1) if match else ""


class HttpClient(Protocol):
    def get(self, url: str) -> HttpResponse:  # pragma: no cover
        ...


def make_ssl_context() -> ssl.SSLContext:
    """Certificate checking that works on a Mac out of the box.

    Python from python.org doesn't use the Mac's certificates, so every
    secure site would fail. The certifi package supplies a current list.
    """
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:  # certifi missing or unreadable: fall back to the system's
        return ssl.create_default_context()


def describe_error(exc: BaseException) -> Tuple[str, str]:
    """(kind, plain-English reason) for a failed connection."""
    reason = getattr(exc, "reason", exc)
    if not isinstance(reason, BaseException):
        reason = exc
    text = str(reason)
    if isinstance(reason, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in text:
        return "ssl", "the site's security certificate is not valid"
    if isinstance(reason, ssl.SSLError):
        return "ssl", "a secure connection could not be made"
    if isinstance(reason, (socket.timeout, TimeoutError)) or "timed out" in text:
        return "timeout", "the site took too long to answer"
    if isinstance(reason, socket.gaierror):
        return "dns", "the site's address could not be found"
    if isinstance(reason, ConnectionRefusedError):
        return "refused", "the site refused the connection"
    return "other", "could not connect (%s)" % text


def _decompress(body: bytes, encoding: str) -> bytes:
    """Undo gzip/deflate compression (also works on a cut-off body)."""
    encoding = encoding.strip().lower()
    if encoding in ("gzip", "x-gzip"):
        try:
            return zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(body)
        except zlib.error:
            return body
    if encoding == "deflate":
        for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
            try:
                return zlib.decompressobj(wbits).decompress(body)
            except zlib.error:
                continue
    return body


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None  # hand the 3xx answer back to the caller


class UrllibHttpClient:
    """Real web requests."""

    def __init__(self, user_agent: str, timeout: float = 15.0, max_bytes: int = 2_000_000):
        self.user_agent = user_agent
        self.timeout = timeout
        self.max_bytes = max_bytes
        self._opener = urllib.request.build_opener(
            _NoRedirects(), urllib.request.HTTPSHandler(context=make_ssl_context())
        )

    def get(self, url: str) -> HttpResponse:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": self.user_agent,
                "Accept": "text/html,application/xhtml+xml;q=0.9,text/plain;q=0.8,*/*;q=0.5",
                "Accept-Language": "en-US,en;q=0.8",
            },
        )
        try:
            response = self._opener.open(request, timeout=self.timeout)
        except urllib.error.HTTPError as exc:  # 3xx (not followed), 4xx and 5xx
            try:
                return self._read(url, exc.code, exc.headers, exc)
            finally:
                exc.close()
        except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError) as exc:
            kind, message = describe_error(exc)
            return HttpResponse(url, error=message, error_kind=kind)
        with response:
            return self._read(url, response.status, response.headers, response)

    def _read(self, url, status, headers, stream) -> HttpResponse:
        header_map = {name.lower(): value for name, value in (headers.items() if headers else [])}
        try:
            body = stream.read(self.max_bytes)
        except (OSError, http.client.HTTPException) as exc:
            kind, message = describe_error(exc)
            return HttpResponse(url, error=message, error_kind=kind)
        body = _decompress(body, header_map.get("content-encoding", ""))
        return HttpResponse(url, status=int(status), headers=header_map, body=body)
