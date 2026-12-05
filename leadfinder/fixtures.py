"""Saved DNS answers and web pages, used by the tests and the offline demo.

Nothing in this module touches the network.

Saved DNS answers are JSON files: one object per file, keyed by DNS name.
Keys starting with "//" are comments. Example::

    {
      "// note": "a domain with Google email and no DMARC record",
      "joes.test": {
        "MX": [[1, "smtp.google.com"]],
        "TXT": ["v=spf1 include:_spf.google.com ~all"]
      },
      "_dmarc.other.test": {"TXT": "TIMEOUT"},
      "gone.test": "NXDOMAIN"
    }

A name that is not listed does not exist (NXDOMAIN). A listed name
without the record type asked for has no such records. "TIMEOUT" or
"SERVFAIL" make the lookup fail, for that name and every name under it
(as when a domain's DNS servers are down). A TXT record given as a list
of strings is one record published in several pieces.

Saved web pages are listed in a manifest (JSON) keyed by exact URL::

    {
      "https://joes.test/robots.txt": {"body": "User-agent: *\\nDisallow: /private/"},
      "https://joes.test/": {"file": "joes/home.html"},
      "http://old.test/": {"status": 301, "headers": {"Location": "https://joes.test/"}},
      "https://down.test/": {"error": "connection refused", "error_kind": "refused"}
    }

A URL that is not listed answers 404 Not Found. "file" paths are
relative to the manifest's folder.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Iterable, List, Tuple, Union

from .dns_client import mx_to_tuple, normalize_name
from .http_client import HttpResponse
from .models import DNS_ERROR, DNS_NOANSWER, DNS_NXDOMAIN, DNS_OK, DnsAnswer

_FAILURES = {
    "TIMEOUT": "DNS lookup timed out",
    "SERVFAIL": "DNS servers could not answer (server failure)",
}


class FixtureError(ValueError):
    pass


def _load_json(path: Path) -> dict:
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except ValueError as exc:
        raise FixtureError("%s is not valid JSON: %s" % (path, exc)) from None
    if not isinstance(data, dict):
        raise FixtureError("%s must hold one JSON object" % path)
    return data


class FixtureResolver:
    """Answers DNS questions from saved JSON data."""

    def __init__(self, zone: Dict[str, object]):
        self._zone: Dict[str, object] = {}
        for name, value in zone.items():
            if name.startswith("//"):
                continue
            self._zone[normalize_name(name)] = value
        self.queries: List[Tuple[str, str]] = []

    @classmethod
    def from_files(cls, paths: Iterable[Union[str, Path]]) -> "FixtureResolver":
        zone: Dict[str, object] = {}
        for path in paths:
            for name, value in _load_json(Path(path)).items():
                if name.startswith("//"):
                    continue
                key = normalize_name(name)
                if key in zone:
                    raise FixtureError("%s is listed twice (again in %s)" % (name, path))
                zone[key] = value
        return cls(zone)

    @classmethod
    def from_dir(cls, directory: Union[str, Path]) -> "FixtureResolver":
        files = sorted(Path(directory).glob("*.json"))
        if not files:
            raise FixtureError("No saved DNS answers (*.json) in %s" % directory)
        return cls.from_files(files)

    def _failing_parent(self, name: str) -> str:
        """The failure marker of the nearest listed parent name, if any."""
        labels = name.split(".")
        for start in range(1, len(labels)):
            parent = self._zone.get(".".join(labels[start:]))
            if parent is not None:
                return parent if isinstance(parent, str) and parent in _FAILURES else ""
        return ""

    def lookup(self, name: str, rdtype: str) -> DnsAnswer:
        name = normalize_name(name)
        rdtype = rdtype.upper()
        self.queries.append((name, rdtype))
        entry = self._zone.get(name)
        if entry is None:
            failure = self._failing_parent(name)
            if failure:
                return DnsAnswer(DNS_ERROR, error=_FAILURES[failure])
        if entry is None or entry == "NXDOMAIN":
            return DnsAnswer(DNS_NXDOMAIN)
        if isinstance(entry, str):
            if entry in _FAILURES:
                return DnsAnswer(DNS_ERROR, error=_FAILURES[entry])
            raise FixtureError("Unknown saved answer for %s: %r" % (name, entry))
        value = entry.get(rdtype)  # type: ignore[union-attr]
        if value is None:
            return DnsAnswer(DNS_NOANSWER)
        if isinstance(value, str):
            if value in _FAILURES:
                return DnsAnswer(DNS_ERROR, error=_FAILURES[value])
            raise FixtureError("Records for %s %s must be a list" % (name, rdtype))
        records = []
        for item in value:
            if rdtype == "TXT":
                records.append("".join(item) if isinstance(item, list) else str(item))
            elif rdtype == "MX":
                records.append(mx_to_tuple(int(item[0]), str(item[1])))
            else:
                records.append(str(item))
        return DnsAnswer(DNS_OK, tuple(records))


_NOT_FOUND_PAGE = b"<!DOCTYPE html><html><body><h1>Not found</h1></body></html>"


class FixtureHttpClient:
    """Serves saved web pages listed in a manifest."""

    def __init__(self, routes: Dict[str, dict], base_dir: Union[str, Path] = "."):
        self._routes = {url: route for url, route in routes.items() if not url.startswith("//")}
        self._base = Path(base_dir)
        self.requests: List[str] = []  # every URL asked for, in order

    @classmethod
    def from_manifest(cls, path: Union[str, Path]) -> "FixtureHttpClient":
        path = Path(path)
        return cls(_load_json(path), path.parent)

    def get(self, url: str) -> HttpResponse:
        self.requests.append(url)
        route = self._routes.get(url)
        if route is None:
            return HttpResponse(
                url, status=404, headers={"content-type": "text/html; charset=utf-8"}, body=_NOT_FOUND_PAGE
            )
        if "error" in route:
            return HttpResponse(url, error=str(route["error"]), error_kind=str(route.get("error_kind", "other")))
        headers = {str(name).lower(): str(value) for name, value in route.get("headers", {}).items()}
        if "file" in route:
            body = (self._base / route["file"]).read_bytes()
            is_text = str(route["file"]).endswith(".txt")
        else:
            body = str(route.get("body", "")).encode("utf-8")
            is_text = url.endswith("/robots.txt")
        headers.setdefault("content-type", "text/plain; charset=utf-8" if is_text else "text/html; charset=utf-8")
        return HttpResponse(url, status=int(route.get("status", 200)), headers=headers, body=body)
