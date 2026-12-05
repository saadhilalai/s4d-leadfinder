"""Looking up public DNS records.

The email checks only ask a "resolver" for records, through one method:
``lookup(name, record_type) -> DnsAnswer``. The real resolver below uses
the dnspython library; tests and the offline demo use saved answers
instead (see fixtures.py). DNS lookups only read public records: nothing
is sent to the business.
"""

from __future__ import annotations

import threading
from typing import Dict, Optional, Sequence, Tuple

try:  # Python 3.8+
    from typing import Protocol
except ImportError:  # pragma: no cover
    Protocol = object  # type: ignore

from .models import DNS_ERROR, DNS_NOANSWER, DNS_NXDOMAIN, DNS_OK, DnsAnswer

FALLBACK_NAMESERVERS = ("1.1.1.1", "8.8.8.8")


class Resolver(Protocol):
    def lookup(self, name: str, rdtype: str) -> DnsAnswer:  # pragma: no cover
        ...


def normalize_name(name: str) -> str:
    return name.strip().rstrip(".").lower()


def txt_to_text(strings: Sequence[bytes]) -> str:
    """Join the pieces of one TXT record into one string.

    Long records are published as several 255-byte pieces. RFC 7208
    section 3.3 says to join them with nothing in between (no spaces).
    """
    return b"".join(strings).decode("utf-8", errors="replace")


def mx_to_tuple(preference: int, exchange: str) -> Tuple[int, str]:
    """(preference, host) with the host lower-cased and the final dot removed.

    A "null MX" (RFC 7505: "this domain takes no email") has the host ".".
    """
    host = exchange.strip().lower()
    if host in (".", ""):
        return (int(preference), ".")
    return (int(preference), host.rstrip("."))


class CachingResolver:
    """Remembers answers for the length of one run.

    Most businesses use Google or Microsoft for email, so their SPF
    records point at the same provider records; this avoids looking
    those up again for every business. Failed lookups are not cached.
    """

    def __init__(self, inner: Resolver):
        self._inner = inner
        self._cache: Dict[Tuple[str, str], DnsAnswer] = {}
        self._lock = threading.Lock()

    def lookup(self, name: str, rdtype: str) -> DnsAnswer:
        key = (normalize_name(name), rdtype.upper())
        with self._lock:
            cached = self._cache.get(key)
        if cached is not None:
            return cached
        answer = self._inner.lookup(*key)
        if answer.status != DNS_ERROR:
            with self._lock:
                self._cache[key] = answer
        return answer


class DnsPythonResolver:
    """Real DNS lookups using the dnspython library.

    Uses the computer's normal DNS servers unless a list is given.
    """

    def __init__(
        self,
        nameservers: Optional[Sequence[str]] = None,
        timeout: float = 4.0,
        lifetime: float = 10.0,
    ):
        import dns.resolver  # imported here so the rest works without it

        servers = list(nameservers or [])
        try:
            resolver = dns.resolver.Resolver(configure=not servers)
        except dns.resolver.NoResolverConfiguration:
            resolver = dns.resolver.Resolver(configure=False)
            servers = servers or list(FALLBACK_NAMESERVERS)
        if servers:
            resolver.nameservers = servers
        elif not resolver.nameservers:
            resolver.nameservers = list(FALLBACK_NAMESERVERS)
        resolver.timeout = timeout
        resolver.lifetime = lifetime
        self._resolver = resolver

    def lookup(self, name: str, rdtype: str) -> DnsAnswer:
        import dns.exception
        import dns.resolver

        rdtype = rdtype.upper()
        qname = normalize_name(name) + "."
        try:
            answer = self._resolver.resolve(qname, rdtype, raise_on_no_answer=False, search=False)
        except dns.resolver.NXDOMAIN:
            return DnsAnswer(DNS_NXDOMAIN)
        except dns.resolver.NoAnswer:
            return DnsAnswer(DNS_NOANSWER)
        except dns.resolver.NoNameservers:
            return DnsAnswer(DNS_ERROR, error="DNS servers could not answer (server failure)")
        except dns.exception.Timeout:
            return DnsAnswer(DNS_ERROR, error="DNS lookup timed out")
        except dns.exception.DNSException as exc:
            return DnsAnswer(DNS_ERROR, error="DNS error: %s" % (exc,))
        if answer.rrset is None:
            return DnsAnswer(DNS_NOANSWER)
        records = []
        for rdata in answer:
            if rdtype == "TXT":
                records.append(txt_to_text(rdata.strings))
            elif rdtype == "MX":
                records.append(mx_to_tuple(rdata.preference, rdata.exchange.to_text()))
            else:
                records.append(rdata.to_text())
        return DnsAnswer(DNS_OK, tuple(records))
