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
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Iterable, List, Tuple, Union

from .dns_client import mx_to_tuple, normalize_name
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
