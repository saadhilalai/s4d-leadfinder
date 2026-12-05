"""Polite page fetching.

Before reading any page, the fetcher:

* refuses directory, map and social sites (the never-visit list);
* reads the site's robots.txt and obeys it;
* waits, so no site gets more than one request every few seconds (or
  less often, if the site's robots.txt asks for a longer "Crawl-delay").

Redirects are followed one step at a time, with the same checks for
every address on the way.
"""

from __future__ import annotations

import codecs
import re
import threading
import time
from dataclasses import dataclass
from typing import Callable, Dict, Iterable, Optional, Union
from urllib.parse import urljoin, urlsplit

from .domains import classify_host, in_scope
from .http_client import HttpClient, HttpResponse
from .robots import RobotsRules, parse_robots, product_token

REDIRECT_CODES = (301, 302, 303, 307, 308)
ROBOTS_MAX_BYTES = 512 * 1024  # RFC 9309: read at least 500 KiB of robots.txt
HTML_TYPES = ("text/html", "application/xhtml+xml")

_META_CHARSET_RE = re.compile(rb"<meta[^>]+charset\s*=\s*[\"']?\s*([A-Za-z0-9_.:\-]+)", re.IGNORECASE)
_LATIN1_NAMES = ("iso-8859-1", "iso8859-1", "latin1", "latin-1", "us-ascii", "ascii")


@dataclass
class FetchResult:
    """What happened when the tool tried to read one page.

    outcome is one of: "ok", "robots_blocked", "directory" (a never-visit
    site), "directory_redirect" (the site redirected to one), "left_site"
    (a redirect to another website, when asked to stay on one site),
    "network_error", "http_error", "not_html", "too_many_redirects" or
    "bad_url".
    """

    url: str
    final_url: str
    outcome: str
    status: Optional[int] = None
    text: str = ""
    detail: str = ""
    error_kind: str = ""

    @property
    def ok(self) -> bool:
        return self.outcome == "ok"


class RateLimiter:
    """Keeps a minimum gap between requests to the same site.

    Safe to share between threads: each caller reserves the next free
    slot for that site, then waits for it.
    """

    def __init__(
        self,
        min_interval: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.min_interval = max(0.0, float(min_interval))
        self._clock = clock
        self._sleep = sleep
        self._next_free: Dict[str, float] = {}
        self._lock = threading.Lock()

    def wait(self, key: str, min_interval: Optional[float] = None) -> float:
        """Wait until the site may be contacted. Returns seconds waited."""
        interval = max(self.min_interval, min_interval or 0.0)
        with self._lock:
            now = self._clock()
            start = max(now, self._next_free.get(key, now))
            self._next_free[key] = start + interval
        delay = start - now
        if delay > 0:
            self._sleep(delay)
        return delay


def decode_html(body: bytes, header_charset: str = "") -> str:
    """Bytes to text: byte-order mark, then HTTP header, then <meta charset>."""
    if body.startswith(codecs.BOM_UTF8):
        return body[len(codecs.BOM_UTF8) :].decode("utf-8", errors="replace")
    candidates = []
    if header_charset:
        candidates.append(header_charset)
    match = _META_CHARSET_RE.search(body[:4096])
    if match:
        candidates.append(match.group(1).decode("ascii", "ignore"))
    candidates.append("utf-8")
    for charset in candidates:
        charset = charset.strip().lower()
        if charset in _LATIN1_NAMES:
            charset = "cp1252"  # what browsers really use for "Latin-1"
        try:
            codecs.lookup(charset)
            return body.decode(charset)
        except (LookupError, UnicodeDecodeError):
            continue
    return body.decode("utf-8", errors="replace")


def _path_and_query(url: str) -> str:
    parts = urlsplit(url)
    return (parts.path or "/") + ("?" + parts.query if parts.query else "")


class PoliteFetcher:
    """Reads pages the polite way (see the module notes)."""

    def __init__(
        self,
        client: HttpClient,
        user_agent: str,
        min_delay: float = 2.0,
        max_crawl_delay: float = 30.0,
        max_redirects: int = 5,
        never_visit: Iterable[str] = (),
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._client = client
        self.robot_name = product_token(user_agent)
        self.max_crawl_delay = max_crawl_delay
        self.max_redirects = max_redirects
        self.never_visit = tuple(never_visit)
        self.limiter = RateLimiter(min_delay, clock=clock, sleep=sleep)
        self._robots: Dict[str, Union[RobotsRules, FetchResult]] = {}
        self._robots_locks: Dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()

    # ------------------------------------------------------------- robots.txt

    def _origin_lock(self, origin: str) -> threading.Lock:
        with self._locks_guard:
            return self._robots_locks.setdefault(origin, threading.Lock())

    def robots_for(self, url: str) -> Union[RobotsRules, FetchResult]:
        """The site's rules, or a FetchResult saying the site is unreachable."""
        parts = urlsplit(url)
        origin = "%s://%s" % (parts.scheme, parts.netloc.lower())
        with self._origin_lock(origin):
            if origin not in self._robots:
                self._robots[origin] = self._download_robots(origin)
            return self._robots[origin]

    def _download_robots(self, origin: str) -> Union[RobotsRules, FetchResult]:
        url = origin + "/robots.txt"
        for _ in range(self.max_redirects + 1):
            host = urlsplit(url).netloc.lower()
            if classify_host(urlsplit(url).hostname or "", self.never_visit).kind == "directory":
                return RobotsRules()  # we won't read it; the site itself is still allowed
            self.limiter.wait(host)
            response = self._client.get(url)
            if response.error:
                return FetchResult(
                    origin + "/",
                    url,
                    "network_error",
                    detail="Could not reach the site: %s." % response.error,
                    error_kind=response.error_kind,
                )
            if response.status in REDIRECT_CODES and response.header("location"):
                url = urljoin(url, response.header("location").strip())
                continue
            if 200 <= response.status < 300:
                text = decode_html(response.body[:ROBOTS_MAX_BYTES], response.charset)
                rules = parse_robots(text, self.robot_name)
                if rules.crawl_delay is not None:
                    rules.crawl_delay = min(rules.crawl_delay, self.max_crawl_delay)
                return rules
            if response.status in (401, 403):
                return RobotsRules(
                    disallow_all=True,
                    reason="The site refuses automated visitors (robots.txt answered %d)." % response.status,
                )
            if response.status == 429 or response.status >= 500:
                return RobotsRules(
                    disallow_all=True,
                    reason="The site's robots.txt couldn't be read (error %d), so the site was "
                    "skipped to be polite." % response.status,
                )
            return RobotsRules()  # 404 and similar: no rules, everything allowed
        return RobotsRules()  # too many redirects: treated as "no robots.txt" (RFC 9309)

    # ------------------------------------------------------------- pages

    def fetch(self, url: str, stay_on_site: Optional[str] = None) -> FetchResult:
        """Read one page.

        stay_on_site: a site key (see domains.site_scope). When given, a
        redirect to any other website is not followed.
        """
        current = url
        for _ in range(self.max_redirects + 1):
            try:
                parts = urlsplit(current)
            except ValueError:
                return FetchResult(url, current, "bad_url", detail="Not a valid web address.")
            if parts.scheme not in ("http", "https") or not parts.hostname:
                return FetchResult(url, current, "bad_url", detail="Not a valid web address.")
            if classify_host(parts.hostname, self.never_visit).kind == "directory":
                if current == url:
                    return FetchResult(url, current, "directory", detail="Directory or social site: never visited.")
                return FetchResult(
                    url,
                    current,
                    "directory_redirect",
                    detail="The site redirects to %s (a directory or social site), which the tool "
                    "doesn't visit." % parts.hostname,
                )

            rules = self.robots_for(current)
            if isinstance(rules, FetchResult):
                return FetchResult(url, current, rules.outcome, detail=rules.detail, error_kind=rules.error_kind)
            if not rules.allows(_path_and_query(current)):
                return FetchResult(
                    url,
                    current,
                    "robots_blocked",
                    detail=rules.reason or "The site's robots.txt asks robots not to read this page.",
                )

            self.limiter.wait(parts.netloc.lower(), rules.crawl_delay)
            response = self._client.get(current)
            if response.error:
                return FetchResult(
                    url, current, "network_error", detail="Could not load the page: %s." % response.error,
                    error_kind=response.error_kind,
                )
            if response.status in REDIRECT_CODES:
                location = response.header("location").strip()
                if not location:
                    return FetchResult(url, current, "http_error", status=response.status, detail="Broken redirect.")
                target = urljoin(current, location)
                if stay_on_site and not in_scope(target, stay_on_site):
                    return FetchResult(
                        url,
                        target,
                        "left_site",
                        status=response.status,
                        detail="The page forwards to another website (%s), which the tool doesn't read."
                        % (urlsplit(target).hostname or target),
                    )
                current = target
                continue
            return self._finish(url, current, response)
        return FetchResult(url, current, "too_many_redirects", detail="The site redirects too many times.")

    def _finish(self, url: str, final_url: str, response: HttpResponse) -> FetchResult:
        if response.status >= 400 or response.status < 200:
            return FetchResult(
                url, final_url, "http_error", status=response.status,
                detail="The page answered with error %d." % response.status,
            )
        content_type = response.content_type
        looks_like_html = response.body.lstrip()[:1] == b"<"
        if content_type and content_type not in HTML_TYPES and not (
            content_type.startswith("text/") and looks_like_html
        ):
            return FetchResult(
                url, final_url, "not_html", status=response.status,
                detail="The address is not a web page (%s)." % content_type,
            )
        return FetchResult(
            url, final_url, "ok", status=response.status, text=decode_html(response.body, response.charset)
        )
