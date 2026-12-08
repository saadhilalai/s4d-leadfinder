"""Published email addresses and the owner's first name.

Two strict rules:

* An email address is only reported if the business published it on the
  pages that were read: as text, as a "mailto:" link, hidden by
  Cloudflare's email protection, or written out as "info [at] joes
  [dot] com". Addresses are never guessed, completed or built from a
  name and a domain.

* The owner's first name is only reported when the site plainly says
  who the owner is ("Hi, I'm Mike, owner of...", "Mike Smith, Owner",
  "Owned and operated by Mike Smith"). When in doubt - two different
  owners named, a customer review signed "Owner", a founder from 1952 -
  it is left blank.
"""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple
from urllib.parse import unquote

from .domains import host_matches, is_free_email_domain, registrable_domain
from .first_names import is_known_first_name, plain
from .html_page import Page
from .signals import where

# --------------------------------------------------------------------------
# Email addresses
# --------------------------------------------------------------------------

_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_EMAIL = r"[A-Za-z0-9][A-Za-z0-9._%+-]{0,63}@" + _LABEL + r"(?:\." + _LABEL + r")*\.[A-Za-z]{2,24}"
EMAIL_RE = re.compile(r"(?<![\w.%+-])(" + _EMAIL + r")(?![\w-])")
_EMAIL_FULL_RE = re.compile(_EMAIL)
_WRITTEN_DOT = r"(?:\s*[\[({]\s*dot\s*[\])}]\s*|\.)"  # "[dot]" (spaces allowed) or a plain "."
OBFUSCATED_EMAIL_RE = re.compile(
    r"(?<![\w.%+-])([A-Za-z0-9][A-Za-z0-9._%+-]*)\s*[\[({]\s*at\s*[\])}]\s*"
    r"([A-Za-z0-9-]+(?:" + _WRITTEN_DOT + r"[A-Za-z0-9-]+)+)",
    re.IGNORECASE,
)
_DOT_RE = re.compile(_WRITTEN_DOT, re.IGNORECASE)
_CREDIT_RE = re.compile(
    r"\b(?:website|web\s*site|site|web\s+design|designed|developed|built|powered|hosted|managed|maintained|"
    r"marketing|seo)\s+(?:by|from)\b",
    re.IGNORECASE,
)

FILE_EXTENSIONS = frozenset(
    "png jpg jpeg gif svg webp bmp ico tif tiff avif css js mjs json xml pdf mp4 webm mov woff woff2 ttf otf eot "
    "php html htm asp aspx".split()
)
PLACEHOLDER_DOMAINS = frozenset(
    "example.com example.org example.net domain.com yourdomain.com yourcompany.com company.com website.com "
    "yoursite.com yourwebsite.com mysite.com test.com sample.com".split()
)
PLACEHOLDER_LOCALS = frozenset(
    "you your yourname name firstname lastname first.last john.doe jane.doe johndoe janedoe user username "
    "someone somebody email youremail example sample test".split()
)
NO_REPLY_RE = re.compile(r"^(?:no-?reply|do-?not-?reply|mailer-daemon|bounces?)(?:[+._-].*)?$", re.IGNORECASE)
TECH_DOMAINS = ("sentry.io", "wixpress.com", "sentry-next.wixpress.com")
BACK_OFFICE_LOCALS = frozenset(
    "careers jobs job hr hiring recruiting employment billing accounting accounts payments invoices ap ar "
    "privacy legal webmaster abuse press media marketing".split()
)


def is_publishable_email(address: str) -> bool:
    """True for a real-looking address (not a placeholder, image name or no-reply)."""
    if not _EMAIL_FULL_RE.fullmatch(address):
        return False
    local, _, domain = address.lower().rpartition("@")
    if ".." in local or local.startswith(".") or local.endswith("."):
        return False
    if domain.rsplit(".", 1)[-1] in FILE_EXTENSIONS:
        return False  # logo@2x.png
    if domain in PLACEHOLDER_DOMAINS or local in PLACEHOLDER_LOCALS:
        return False
    if NO_REPLY_RE.match(local) or host_matches(domain, TECH_DOMAINS):
        return False
    return True


def emails_in_mailto(href: str) -> List[str]:
    """'mailto:Info@Joes.com?subject=Hi' -> ['info@joes.com']."""
    addresses = unquote(href.split(":", 1)[1] if ":" in href else "").split("?", 1)[0]
    return [part.strip().lower() for part in re.split(r"[,;]", addresses) if part.strip()]


def emails_in_text(text: str) -> List[str]:
    """Addresses written on the page, leaving out web-designer credits."""
    found = []
    for match in EMAIL_RE.finditer(text):
        line_start = text.rfind("\n", 0, match.start()) + 1
        line_end = text.find("\n", match.end())
        line = text[line_start : line_end if line_end != -1 else len(text)]
        if _CREDIT_RE.search(line):
            continue
        found.append(match.group(1).lower())
    for match in OBFUSCATED_EMAIL_RE.finditer(text):
        domain = _DOT_RE.sub(".", match.group(2))
        found.append(("%s@%s" % (match.group(1), domain)).lower())
    return found


@dataclass
class EmailFinding:
    best: str = ""
    others: List[str] = field(default_factory=list)
    where: str = ""  # page the best address was found on, in words ("the contact page")
    url: str = ""  # web address of that page
    notes: List[str] = field(default_factory=list)


def find_public_emails(pages: Sequence[Page], site_domain: str = "") -> EmailFinding:
    """Every published address, with the most useful one picked out.

    Preference: an address on the business's own domain, then a free
    mailbox (Gmail, Yahoo...), then anything else. Back-office addresses
    (billing@, careers@...) come last.
    """
    seen: List[Tuple[str, Page]] = []
    for page in pages:
        candidates: List[str] = []
        for link in page.links:
            if link.url.lower().startswith("mailto:"):
                candidates.extend(emails_in_mailto(link.url))
        candidates.extend(email.lower() for email in page.protected_emails)
        candidates.extend(emails_in_text(page.claim_text))
        for address in candidates:
            if is_publishable_email(address) and address not in (a for a, _ in seen):
                seen.append((address, page))
    if not seen:
        return EmailFinding()

    own = registrable_domain(site_domain) if site_domain else ""

    def rank(item: Tuple[str, Page]) -> Tuple[int, int]:
        local, _, domain = item[0].rpartition("@")
        if own and registrable_domain(domain) == own:
            group = 0
        elif is_free_email_domain(domain):
            group = 1
        else:
            group = 2
        return group, 1 if local in BACK_OFFICE_LOCALS else 0

    ordered = sorted(seen, key=rank)  # stable: page order within each group
    best, best_page = ordered[0]
    finding = EmailFinding(best=best, others=[a for a, _ in ordered[1:]], where=where(best_page), url=best_page.url)
    if own and rank(ordered[0])[0] == 2:
        finding.notes.append("The email address published on the site (%s) is not on their website's domain." % best)
    return finding


# --------------------------------------------------------------------------
# Owner's first name
# --------------------------------------------------------------------------

_UPPER = "A-ZÀ-ÖØ-Ý"
_LOWER = "a-zß-öø-ÿ"
NAME = r"[%s][%s]+(?:-[%s][%s]+)?" % (_UPPER, _LOWER, _UPPER, _LOWER)
LAST = r"(?:Mc|Mac|O'|D')?[%s][A-Za-zß-öø-ÿ'\-]+" % _UPPER
_PERSON = (
    r"(?P<first>" + NAME + r")"
    r"(?:\s+\"(?P<nick>" + NAME + r")\")?"
    r"(?P<initial>\s+[A-Z]\.)?"
    r"(?P<last>(?:\s+" + LAST + r"){0,3})"
)
_OWNER_WORD = r"(?:[Cc]o-?)?(?:[Oo]wner|OWNER|[Ff]ounder|FOUNDER)|[Pp]roprietor"
_NOT_A_COMPOUND = r"(?![\w-])(?!'s\b)"  # not "Owner-operated", "Owners", "owner's"

# "Mike Smith, Owner" / "Mike Smith - Owner/Operator" / "Mike Smith (Founder)"
TITLE_AFTER_NAME_RE = re.compile(
    r"(?=(?<![\w'])" + _PERSON + r"(?:,?\s+(?:Jr|Sr)\.?|\s+I{2,3})?"
    r"\s*(?:,|-|\||:|\(|\n)\s*(?:[Tt]he\s+|[Oo]ur\s+)?(?:[Pp]roud\s+)?(?P<title>" + _OWNER_WORD + r")"
    + _NOT_A_COMPOUND + r")"
)
# "Owner: Mike Smith" / "Founder - Mike Smith" / "Owner/Operator: Mike"
TITLE_BEFORE_NAME_RE = re.compile(
    r"(?<![\w-])(?:" + _OWNER_WORD + r")(?:\s*(?:/|&|and)\s*[Oo]perator)?\s*(?::|-|\|)\s*" + _PERSON
)
# "Meet the Owner: Mike Smith" / "Meet our founder, Mike" / "Meet the owner" heading, name below
MEET_THE_OWNER_RE = re.compile(
    r"\b(?:[Mm]eet|MEET|[Aa]bout|ABOUT)\s+(?:[Tt]he|[Oo]ur|THE|OUR)\s+(?:" + _OWNER_WORD + r")(?![\w-])"
    r"\s*[,:\-]?\s*" + _PERSON
)
# "Meet Mike, the owner"
MEET_NAME_RE = re.compile(
    r"\b[Mm]eet\s+" + _PERSON + r"\s*,\s*(?:[Tt]he\s+|[Oo]ur\s+|[Yy]our\s+)?(?:[Pp]roud\s+)?(?:" + _OWNER_WORD + r")"
    + _NOT_A_COMPOUND
)
# "Owned and operated by Mike Smith" / "Founded by Mike Smith in 2015"
OWNED_BY_RE = re.compile(
    r"\b(?P<verb>[Oo]wned(?:\s+(?:and|&)\s+[Oo]perated)?|[Rr]un|[Ff]ounded|[Ss]tarted|[Ee]stablished)\s+by\s+"
    + _PERSON
)
# "Hi, I'm Mike" / "My name is Mike Smith" (an owner clause must follow)
INTRO_RE = re.compile(r"(?:\bI'm|\bI\s+am|\b[Mm]y\s+name\s+is|\b[Tt]his\s+is)\s+" + _PERSON)
_SELF_OWNER_AFTER_NAME_RE = re.compile(
    r"^\s*[,\-]?\s*(?:and\s+)?(?:I'm\s+|I\s+am\s+)?(?:[Tt]he\s+|[Yy]our\s+|[Aa]\s+|[Ii]ts\s+)?"
    r"(?:[Pp]roud\s+|[Ll]ocal\s+|[Cc]urrent\s+)?(?:" + _OWNER_WORD + r")" + _NOT_A_COMPOUND
)
# "I own Acme", "I'm proud to run this company", "I started Acme in 2009"
# (not "I started working in 1995"). Ends just before what is owned.
_I_OWN = (
    r"I(?:'m|\s+am)?\s+(?:proud\s+to\s+|happy\s+to\s+)?(?:own|run)\s+(?:and\s+operate\s+)?(?=this|the|my|our|[A-Z])"
    r"|I\s+(?:founded|started|opened|launched)\s+(?=this|the|my|our|[A-Z])"
    r"|I(?:'ve|\s+have)\s+(?:owned|run)\s+"
)
_SELF_OWNER_ANYWHERE_RE = re.compile(r"\b(?:" + _I_OWN + r")")
_NEXT_SENTENCE_OWNER_RE = re.compile(
    r"^(?:I'm|I\s+am)\s+(?:the\s+|your\s+|a\s+)?(?:proud\s+)?(?:" + _OWNER_WORD + r")" + _NOT_A_COMPOUND
    + r"|^(?:" + _I_OWN + r")"
)
_OF_ORG_RE = re.compile(r"^\s*(?:of|at)\s+((?:[A-Z0-9][\w'&.\-]*)(?:\s+(?:[A-Z0-9&][\w'&.\-]*|of|and|the))*)")
_ORG_RE = re.compile(r"^\s*((?:[A-Z0-9][\w'&.\-]*)(?:\s+(?:[A-Z0-9&][\w'&.\-]*|of|and|the))*)")
_TITLE_PREFIX_OK_RE = re.compile(r"(?:^|[:|\-,(\u00b7\u2022]|\b(?:[Tt]he|[Oo]ur|[Pp]roud|[Mm]eet))\s*$")
_ANOTHER_NAME_AFTER_RE = re.compile(r"^\s*(?:and|&)\s+[%s][%s]" % (_UPPER, _LOWER))  # not "and I'm"
_ANOTHER_NAME_BEFORE_RE = re.compile(r"[%s][%s]+\s+(?:and|&)\s+$" % (_UPPER, _LOWER))
_ATTRIBUTION_RE = re.compile(r"^\s*[-~\"]\s*$")  # "- Maria G., Owner, Taqueria Lupita" (a review)
_SENTENCE_END_RE = re.compile(r"(?<!\b[A-Z])(?<!\bMr)(?<!\bMs)(?<!\bDr)(?<!\bJr)(?<!\bSr)(?<!\bSt)[.!?]+(?=\s|$)|\n")
_OLD_FAMILY_RE = re.compile(
    r"\b(?:grand(?:father|mother|pa|ma|son|daughter)|father|mother|dad|great[\s-]grand\w*|generations?|late)\b",
    re.IGNORECASE,
)
_YEAR_RE = re.compile(r"\b(19\d\d|20\d\d)\b")

BUSINESS_WORDS = frozenset(
    """
    plumbing plumbers plumber electric electrical electricians electrician hvac heating cooling air ac
    conditioning roofing roofers roof services service company co llc inc incorporated corp group
    enterprises solutions systems pest control termite lawn lawns landscaping landscape pools pool spa
    construction contractors contractor remodeling renovations repair repairs cleaning cleaners maids maid
    janitorial garage doors door fence fencing locksmith locksmiths lock auto automotive towing painting
    painters concrete tree trees septic water restoration foundation flooring floors solar moving movers
    storage glass windows gutters gutter mechanical pros pro experts masters brothers bros sons family team
    crew texas houston katy sugar land pasadena baytown cypress spring humble pearland friendswood league city
    home homes house handyman appliance appliances carpet pressure washing irrigation sprinklers drains drain
    sewer rooter mold inspections inspection security alarm generators generator dryer vent chimney
    """.split()
)
NOT_NAMES = frozenset(
    """
    the a an our your my here there proud glad happy excited licensed certified available not sure always
    ready committed dedicated passionate honored thankful grateful local texas houston owner founder
    family veteran military woman women hispanic black independent locally proudly fully insured bonded
    """.split()
)


@dataclass
class OwnerFinding:
    first_name: str = ""
    evidence: str = ""
    note: str = ""
    ambiguous: bool = False


@dataclass
class _Candidate:
    first: str
    last: str
    evidence: str
    span: Tuple[int, int]


def _sentence_bounds(text: str, start: int, end: int) -> Tuple[int, int]:
    left = 0
    for match in _SENTENCE_END_RE.finditer(text, 0, start):
        left = match.end()
    following = _SENTENCE_END_RE.search(text, end)
    right = following.end() if following else len(text)
    return left, right


def _evidence(text: str, start: int, end: int) -> str:
    left, right = _sentence_bounds(text, start, end)
    sentence = " ".join(text[left:right].split())
    return sentence if len(sentence) <= 140 else sentence[:137].rstrip() + "..."


def _uppercase_lines_to_title(text: str) -> str:
    """'MIKE SMITH | OWNER' -> 'Mike Smith | Owner' (short all-caps lines only)."""
    lines = []
    for line in text.split("\n"):
        if len(line) <= 80 and any(ch.isalpha() for ch in line) and line.upper() == line:
            line = " ".join(word.capitalize() for word in line.split(" "))
        lines.append(line)
    return "\n".join(lines)


def _last_name_words(last: str) -> List[str]:
    return [word for word in last.split() if word]


def _is_business_like(words: Sequence[str]) -> bool:
    return any(plain(word.strip("'-.")) in BUSINESS_WORDS for word in words)


def _plausible_first_name(name: str, strict: bool) -> bool:
    if is_known_first_name(name):
        return True
    if strict:
        return False
    lowered = plain(name)
    return lowered not in NOT_NAMES and lowered not in BUSINESS_WORDS and 2 <= len(name) <= 15


def _org_matches_business(text_after: str, business_name: str, needs_of: bool = True) -> bool:
    """'Owner of Taqueria Lupita' on a plumber's site is a customer, not the owner.

    True when no business is named after the owner words, or when the
    named business shares a word with the business being checked.
    """
    match = (_OF_ORG_RE if needs_of else _ORG_RE).match(text_after)
    if not match or not business_name:
        return True
    ignore = {"the", "and", "of", "llc", "inc", "co", "company", "services", "service"}
    org_words = {plain(w).strip("'") for w in re.findall(r"[\w']+", match.group(1))} - ignore
    business_words = {plain(w).strip("'") for w in re.findall(r"[\w']+", business_name)} - ignore
    return not org_words or bool(org_words & business_words)


def _looks_historical(sentence: str, this_year: int) -> bool:
    """A founder from long ago ("founded by my grandfather in 1952") may not run it today."""
    years = [int(year) for year in _YEAR_RE.findall(sentence)]
    return bool(_OLD_FAMILY_RE.search(sentence)) or any(year < this_year - 30 for year in years)


class _OwnerSearch:
    def __init__(self, text: str, business_name: str, this_year: int):
        self.text = _uppercase_lines_to_title(text)
        self.business_name = business_name
        self.this_year = this_year
        self.candidates: List[_Candidate] = []
        self.taken: List[Tuple[int, int]] = []
        self.two_people = False

    def _inside_taken(self, position: int) -> bool:
        return any(start <= position < end for start, end in self.taken)

    def _add(self, match: "re.Match[str]", strict: bool, span: Optional[Tuple[int, int]] = None) -> None:
        first = match.group("nick") or match.group("first")
        start, end = span or (match.start(), match.end())
        if self._inside_taken(match.start("first")):
            return
        last_words = _last_name_words(match.group("last") or "")
        if _is_business_like([match.group("first")] + last_words):
            return
        if not _plausible_first_name(match.group("first"), strict):
            return
        if _ANOTHER_NAME_BEFORE_RE.search(self.text[max(0, match.start("first") - 40) : match.start("first")]):
            self.two_people = True
            return
        if _ANOTHER_NAME_AFTER_RE.match(self.text[match.end("last") :]):
            self.two_people = True
            return
        self.taken.append((start, end))
        self.candidates.append(
            _Candidate(first=first, last=" ".join(last_words), evidence=_evidence(self.text, start, end), span=(start, end))
        )

    def run(self) -> None:
        text = self.text
        for match in INTRO_RE.finditer(text):
            rest_start = match.end()
            _, sentence_end = _sentence_bounds(text, match.start(), match.end())
            rest = text[rest_start:sentence_end]
            if rest.startswith("'s"):
                continue  # "This is Mike's Plumbing"
            title = _SELF_OWNER_AFTER_NAME_RE.match(rest)
            if title:
                if _org_matches_business(rest[title.end() :], self.business_name):
                    self._add(match, strict=False, span=(match.start(), sentence_end))
                continue
            owns = _SELF_OWNER_ANYWHERE_RE.search(rest)
            if owns:
                if _org_matches_business(rest[owns.end() :], self.business_name, needs_of=False):
                    self._add(match, strict=False, span=(match.start(), sentence_end))
                continue
            next_sentence = text[sentence_end:].lstrip()
            owner_next = _NEXT_SENTENCE_OWNER_RE.match(next_sentence)
            if owner_next:
                after = next_sentence[owner_next.end() :]
                if _org_matches_business(after, self.business_name) and _org_matches_business(
                    after, self.business_name, needs_of=False
                ):
                    self._add(match, strict=False, span=(match.start(), sentence_end))

        for match in MEET_NAME_RE.finditer(text):
            self._add(match, strict=False)
        for match in MEET_THE_OWNER_RE.finditer(text):
            left, right = _sentence_bounds(text, match.end("first"), match.end("first"))
            if "ounder" in match.group(0).lower() and _looks_historical(text[left:right], self.this_year):
                continue
            self._add(match, strict=True)

        for match in TITLE_AFTER_NAME_RE.finditer(text):
            line_start = text.rfind("\n", 0, match.start()) + 1
            if _ATTRIBUTION_RE.match(text[line_start : match.start()]) and text[line_start : match.start()].strip():
                continue  # a signed customer review
            if match.group("initial") and not match.group("last").strip():
                continue  # "Maria G., Owner": how reviews are signed
            title_end = match.end("title")
            if not _org_matches_business(text[title_end:], self.business_name):
                continue
            self._add(match, strict=True, span=(match.start(), title_end))

        for match in TITLE_BEFORE_NAME_RE.finditer(text):
            line_start = text.rfind("\n", 0, match.start()) + 1
            if not _TITLE_PREFIX_OK_RE.search(text[line_start : match.start()]):
                continue  # "Business Owner: Maria" signs a customer review
            self._add(match, strict=True)

        for match in OWNED_BY_RE.finditer(text):
            if match.group("verb").lower() in ("founded", "started", "established"):
                left, right = _sentence_bounds(text, match.start(), match.end())
                if _looks_historical(text[left:right], self.this_year):
                    continue
            self._add(match, strict=True)


def _same_person(a: _Candidate, b: _Candidate) -> bool:
    if plain(a.first) == plain(b.first):
        return True
    return bool(a.last and b.last and plain(a.last) == plain(b.last) and plain(a.first)[:1] == plain(b.first)[:1])


def find_owner_first_name(
    pages: Sequence[Page], business_name: str = "", this_year: Optional[int] = None
) -> OwnerFinding:
    """The owner's first name, only when a page clearly says who the owner is."""
    this_year = this_year or datetime.date.today().year
    found: List[Tuple[_Candidate, Page]] = []
    two_people = False
    for page in pages:
        search = _OwnerSearch(page.text, business_name, this_year)
        search.run()
        two_people = two_people or search.two_people
        found.extend((candidate, page) for candidate in search.candidates)

    people: List[Tuple[_Candidate, Page]] = []
    for candidate, page in found:
        if not any(_same_person(candidate, other) for other, _ in people):
            people.append((candidate, page))

    if len(people) == 1:
        candidate, page = people[0]
        return OwnerFinding(
            first_name=candidate.first,
            evidence='%s says: "%s"' % (where(page)[0].upper() + where(page)[1:], candidate.evidence),
        )
    if len(people) > 1:
        names = ", ".join(candidate.first for candidate, _ in people)
        return OwnerFinding(
            note="More than one owner is named (%s), so the first name was left blank." % names, ambiguous=True
        )
    if two_people:
        return OwnerFinding(note="The site names two owners together, so the first name was left blank.", ambiguous=True)
    return OwnerFinding()
