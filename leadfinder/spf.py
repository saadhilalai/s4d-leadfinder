"""Approved senders list (SPF) check, following RFC 7208.

A domain's SPF record lists the servers allowed to send its email. The
check reports one of:

* ok      - exactly one valid record;
* missing - no SPF record at all;
* broken  - inboxes can't use it (RFC 7208 "permerror"): two or more
            records, a typo such as "inlcude:", an invalid entry, more
            than 10 DNS lookups, or an "include:" that points to a
            domain with no (or a broken) SPF record;
* error   - the lookup itself failed, so nothing can be said.
"""

from __future__ import annotations

import difflib
import ipaddress
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .dns_client import Resolver, normalize_name
from .models import DNS_ERROR, DNS_OK, SpfResult

MAX_LOOKUPS = 10  # RFC 7208 section 4.6.4
_HARD_STOP = 40  # stop following includes after this many lookups

MECHANISMS = ("all", "include", "a", "mx", "ptr", "ip4", "ip6", "exists")
MODIFIERS = ("redirect", "exp")
EXTENSION_MODIFIERS = ("ra", "rp", "rr")  # reporting extensions, RFC 6652
LOOKUP_MECHANISMS = ("include", "a", "mx", "ptr", "exists")
_KNOWN_NAMES = MECHANISMS + MODIFIERS

_MODIFIER_RE = re.compile(r"([A-Za-z][A-Za-z0-9\-_.]*)=(.*)", re.DOTALL)
_MECHANISM_RE = re.compile(r"([+\-~?]?)([A-Za-z][A-Za-z0-9]*)(.*)", re.DOTALL)
_MACRO_BODY_RE = re.compile(r"[slodiphcrtv][0-9]*r?[.\-+,/_=]*", re.IGNORECASE)
_TOPLABEL_END_RE = re.compile(
    r"\.(?:[A-Za-z0-9]*[A-Za-z][A-Za-z0-9]*|[A-Za-z0-9]+-[A-Za-z0-9\-]*[A-Za-z0-9])\.?$"
)
_IP4_CIDR_RE = re.compile(r"0|[1-9][0-9]?")
_IP6_CIDR_RE = re.compile(r"0|[1-9][0-9]{0,2}")
_DUAL_CIDR_RE = re.compile(r"((?:/[0-9]+)?(?://[0-9]+)?)$")
_NEAR_SPF_RE = re.compile(r"^\W*(?:v\s*=\s*)?spf\s*[0-9]", re.IGNORECASE)


@dataclass
class SpfTerm:
    """One entry of an SPF record, such as "include:_spf.google.com"."""

    text: str
    name: str  # lower-cased mechanism or modifier name
    qualifier: str = ""  # "+", "-", "~", "?" or "" (mechanisms only)
    value: str = ""  # the domain or address after ":" or "="
    modifier: bool = False


@dataclass
class ParsedSpf:
    record: str
    terms: List[SpfTerm] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    typo: bool = False  # at least one error looks like a misspelling

    @property
    def mechanisms(self) -> List[SpfTerm]:
        return [term for term in self.terms if not term.modifier]

    @property
    def has_all(self) -> bool:
        return any(term.name == "all" for term in self.mechanisms)


# --------------------------------------------------------------------------
# Recognising SPF records
# --------------------------------------------------------------------------


def is_spf_record(text: str) -> bool:
    """True for a TXT record that starts with "v=spf1" (RFC 7208 4.5)."""
    lower = text.lower()
    return lower == "v=spf1" or lower.startswith("v=spf1 ")


def looks_like_spf(text: str) -> bool:
    """True for a record that was meant to be SPF but is malformed.

    For example '"v=spf1 ..."' with stray quotes, "spf1 include:..." or
    "v=spf1include:...". Inboxes ignore such records.
    """
    if is_spf_record(text):
        return False
    lower = text.strip().lower()
    if lower.startswith("spf2.0/"):  # old Microsoft Sender ID, not SPF
        return False
    return bool(_NEAR_SPF_RE.match(lower)) or "v=spf1" in lower


# --------------------------------------------------------------------------
# Syntax
# --------------------------------------------------------------------------


def _scan_macro_string(text: str) -> Optional[int]:
    """Check SPF "macro-string" syntax.

    Returns the index where the final run of plain characters starts
    (len(text) when the text ends with a macro), or None if invalid.
    """
    i = 0
    tail_start = 0
    while i < len(text):
        char = text[i]
        if char == "%":
            if i + 1 >= len(text):
                return None
            following = text[i + 1]
            if following in "%_-":
                i += 2
                tail_start = i
                continue
            if following != "{":
                return None
            close = text.find("}", i)
            if close == -1 or not _MACRO_BODY_RE.fullmatch(text[i + 2 : close]):
                return None
            i = close + 1
            tail_start = i
            continue
        if not 0x21 <= ord(char) <= 0x7E:
            return None
        i += 1
    return tail_start


def is_valid_domain_spec(spec: str) -> bool:
    """RFC 7208 "domain-spec": a domain name, possibly with macros."""
    if not spec or len(spec) > 253:
        return False
    tail_start = _scan_macro_string(spec)
    if tail_start is None:
        return False
    tail = spec[tail_start:]
    if not tail:
        return True  # ends with a macro, e.g. "%{d}"
    if ".." in tail:
        return False
    return bool(_TOPLABEL_END_RE.search(tail))


def _valid_ip4(value: str) -> bool:
    address, slash, cidr = value.partition("/")
    try:
        ipaddress.IPv4Address(address)
    except ValueError:
        return False
    if slash:
        return bool(_IP4_CIDR_RE.fullmatch(cidr)) and int(cidr) <= 32
    return True


def _valid_ip6(value: str) -> bool:
    address, slash, cidr = value.partition("/")
    try:
        ipaddress.IPv6Address(address)
    except ValueError:
        return False
    if slash:
        return bool(_IP6_CIDR_RE.fullmatch(cidr)) and int(cidr) <= 128
    return True


def _valid_dual_cidr(cidr: str) -> bool:
    match = re.fullmatch(r"(?:/([0-9]+))?(?://([0-9]+))?", cidr)
    if not match:
        return False
    ip4, ip6 = match.group(1), match.group(2)
    if ip4 is not None and (not _IP4_CIDR_RE.fullmatch(ip4) or int(ip4) > 32):
        return False
    if ip6 is not None and (not _IP6_CIDR_RE.fullmatch(ip6) or int(ip6) > 128):
        return False
    return True


def _suggest(name: str, cutoff: float) -> Optional[str]:
    matches = difflib.get_close_matches(name.lower(), _KNOWN_NAMES, n=1, cutoff=cutoff)
    return matches[0] if matches else None


def _mechanism_value(name: str, rest: str, text: str) -> Tuple[Optional[str], str]:
    """Check what follows a mechanism name. Returns (error, value)."""
    if name == "all":
        if rest:
            return "'%s': nothing may follow 'all'." % text, ""
        return None, ""
    if name in ("include", "exists"):
        if not rest.startswith(":"):
            return "'%s' needs ':' and a domain after '%s'." % (text, name), ""
        if not is_valid_domain_spec(rest[1:]):
            return "'%s' does not point to a valid domain." % text, ""
        return None, rest[1:]
    if name in ("a", "mx"):
        match = _DUAL_CIDR_RE.search(rest)
        body, cidr = rest[: match.start()], match.group(1)
        if cidr and not _valid_dual_cidr(cidr):
            return "'%s' has an invalid network size." % text, ""
        if not body:
            return None, ""
        if not body.startswith(":"):
            return "'%s' is not a valid entry." % text, ""
        if not is_valid_domain_spec(body[1:]):
            return "'%s' does not point to a valid domain." % text, ""
        return None, body[1:]
    if name == "ptr":
        if not rest:
            return None, ""
        if not rest.startswith(":") or not is_valid_domain_spec(rest[1:]):
            return "'%s' does not point to a valid domain." % text, ""
        return None, rest[1:]
    if name == "ip4":
        if not rest.startswith(":") or not _valid_ip4(rest[1:]):
            return "'%s' is not a valid IPv4 address." % text, ""
        return None, rest[1:]
    # ip6
    if not rest.startswith(":") or not _valid_ip6(rest[1:]):
        return "'%s' is not a valid IPv6 address." % text, ""
    return None, rest[1:]


def _parse_term(text: str, parsed: ParsedSpf) -> None:
    if text.lower() == "v=spf1":
        parsed.errors.append("'v=spf1' appears twice, as if two records were merged into one.")
        return

    modifier = _MODIFIER_RE.fullmatch(text)
    if modifier:
        name, value = modifier.group(1).lower(), modifier.group(2)
        if name in MODIFIERS:
            if not is_valid_domain_spec(value):
                parsed.errors.append("'%s' does not point to a valid domain." % text)
                return
        elif name not in EXTENSION_MODIFIERS:
            suggestion = _suggest(name, cutoff=0.75)
            if suggestion:
                parsed.errors.append("'%s' is not valid (probably a typo of '%s')." % (text, suggestion))
                parsed.typo = True
                return
            if _scan_macro_string(value) is None:
                parsed.errors.append("'%s' is not a valid entry." % text)
                return
            parsed.warnings.append("Unknown setting '%s=' is ignored by inboxes." % name)
        parsed.terms.append(SpfTerm(text, name, value=value, modifier=True))
        return

    mechanism = _MECHANISM_RE.fullmatch(text)
    if not mechanism:
        parsed.errors.append("'%s' is not a valid entry." % text)
        return
    qualifier, name, rest = mechanism.group(1), mechanism.group(2).lower(), mechanism.group(3)
    if name not in MECHANISMS:
        suggestion = _suggest(name, cutoff=0.6)
        if suggestion in ("ip4", "ip6"):  # "ip:" or "ipv4:" - judge by the address
            suggestion = "ip6" if ":" in rest[1:] else "ip4"
        if suggestion:
            parsed.errors.append("'%s' is not valid (probably a typo of '%s')." % (text, suggestion))
            parsed.typo = True
        else:
            parsed.errors.append("'%s' is not a valid entry." % text)
        return
    error, value = _mechanism_value(name, rest, text)
    if error:
        parsed.errors.append(error)
        return
    parsed.terms.append(SpfTerm(text, name, qualifier=qualifier, value=value))


def parse_spf(record: str) -> ParsedSpf:
    """Check the syntax of one SPF record (RFC 7208 section 12)."""
    parsed = ParsedSpf(record=record)
    pieces = record.split()
    if not pieces or pieces[0].lower() != "v=spf1":
        parsed.errors.append("The record must start with 'v=spf1'.")
        return parsed
    for text in pieces[1:]:
        _parse_term(text, parsed)

    for name in MODIFIERS:
        count = sum(1 for term in parsed.terms if term.modifier and term.name == name)
        if count > 1:
            parsed.errors.append("'%s=' appears %d times; it may appear only once." % (name, count))

    alls = [term for term in parsed.mechanisms if term.name == "all"]
    if alls:
        if alls[0].qualifier in ("", "+"):
            parsed.warnings.append("It ends in '+all', which approves every server in the world.")
        position = parsed.terms.index(alls[0])
        ignored = [term.text for term in parsed.terms[position + 1 :] if not term.modifier]
        if ignored:
            parsed.warnings.append("Entries after 'all' are never used: %s." % ", ".join(ignored))
    if any(term.name == "ptr" for term in parsed.mechanisms):
        parsed.warnings.append("It uses 'ptr', which is outdated; some inboxes ignore it.")
    return parsed


def allows_anyone(parsed: ParsedSpf) -> bool:
    """True when the first "all" approves everyone ("+all" or "all")."""
    for term in parsed.mechanisms:
        if term.name == "all":
            return term.qualifier in ("", "+")
    return False


# --------------------------------------------------------------------------
# Following include: and redirect=
# --------------------------------------------------------------------------


class _LookupCounter:
    """Counts the DNS lookups an inbox would need, following includes.

    Like common SPF checkers, this counts every entry that needs a DNS
    lookup (include, a, mx, ptr, exists, and redirect when there is no
    "all"), including those inside included records.
    """

    def __init__(self, resolver: Resolver):
        self.resolver = resolver
        self.count = 0
        self.problems: List[str] = []
        self.kind = ""
        self.incomplete = False
        self._path: List[str] = []

    def _problem(self, kind: str, message: str) -> None:
        if not self.problems:
            self.kind = kind
            self.problems.append(message)

    def walk(self, domain: str, parsed: ParsedSpf) -> None:
        self._path.append(normalize_name(domain))
        try:
            has_all = parsed.has_all
            for term in parsed.terms:
                if self.problems or self.count > _HARD_STOP:
                    return
                if term.modifier:
                    if term.name == "redirect" and not has_all:
                        self.count += 1
                        self._follow(term.value)
                    continue
                if term.name in LOOKUP_MECHANISMS:
                    self.count += 1
                    if term.name == "include":
                        self._follow(term.value)
        finally:
            self._path.pop()

    def _follow(self, target: str) -> None:
        if "%" in target:
            return  # uses macros; only resolvable when a real email arrives
        target = normalize_name(target)
        if target in self._path:
            self._problem("loop", "It includes %s, which leads back to itself in a loop." % target)
            return
        answer = self.resolver.lookup(target, "TXT")
        if answer.status == DNS_ERROR:
            self.incomplete = True
            return
        texts = list(answer.records) if answer.status == DNS_OK else []
        records = [text for text in texts if is_spf_record(text)]
        if not records:
            self._problem(
                "include_missing",
                "It points to %s, which has no SPF record, so inboxes treat it as broken." % target,
            )
            return
        if len(records) > 1:
            self._problem(
                "include_broken",
                "It points to %s, which has %d SPF records, so inboxes treat it as broken."
                % (target, len(records)),
            )
            return
        parsed = parse_spf(records[0])
        if parsed.errors:
            self._problem(
                "include_broken",
                "It points to %s, whose SPF record has an error: %s" % (target, parsed.errors[0]),
            )
            return
        self.walk(target, parsed)


# --------------------------------------------------------------------------
# The check
# --------------------------------------------------------------------------


def check_spf(domain: str, resolver: Resolver) -> SpfResult:
    answer = resolver.lookup(domain, "TXT")
    if answer.status == DNS_ERROR:
        return SpfResult("error", problems=["Couldn't look up the SPF record: %s" % answer.error])

    texts = list(answer.records) if answer.status == DNS_OK else []
    records = [text for text in texts if is_spf_record(text)]
    malformed = [text for text in texts if looks_like_spf(text)]

    if not records:
        if malformed:
            return SpfResult(
                "broken",
                record=malformed[0],
                problem_kind="malformed",
                problems=[
                    "A record that looks like SPF doesn't start with 'v=spf1 ', so inboxes ignore it."
                ],
            )
        return SpfResult("missing", problems=["No SPF record found."])

    if len(records) > 1:
        return SpfResult(
            "broken",
            record=" | ".join(records),
            problem_kind="multiple",
            problems=[
                "There are %d SPF records. There must be exactly one, so inboxes treat it as broken."
                % len(records)
            ],
        )

    record = records[0]
    parsed = parse_spf(record)
    warnings = list(parsed.warnings)
    if malformed:
        warnings.append("There is also a malformed SPF-like record, which inboxes ignore.")
    anyone = allows_anyone(parsed)
    if parsed.errors:
        return SpfResult(
            "broken",
            record=record,
            problems=parsed.errors,
            warnings=warnings,
            problem_kind="typo" if parsed.typo else "syntax",
            allows_anyone=anyone,
        )

    counter = _LookupCounter(resolver)
    counter.walk(domain, parsed)
    if counter.incomplete:
        warnings.append("Some included records couldn't be looked up, so this check is incomplete.")
    if counter.problems:
        return SpfResult(
            "broken",
            record=record,
            problems=counter.problems,
            warnings=warnings,
            problem_kind=counter.kind,
            lookups=counter.count,
            allows_anyone=anyone,
        )
    if counter.count > MAX_LOOKUPS:
        return SpfResult(
            "broken",
            record=record,
            problems=[
                "It needs %d DNS lookups; the limit is %d, so inboxes treat it as broken."
                % (counter.count, MAX_LOOKUPS)
            ],
            warnings=warnings,
            problem_kind="too_many_lookups",
            lookups=counter.count,
            allows_anyone=anyone,
        )
    return SpfResult("ok", record=record, warnings=warnings, lookups=counter.count, allows_anyone=anyone)
