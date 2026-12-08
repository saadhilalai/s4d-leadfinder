"""Reading one business's own website.

Pages read, at most three, all on the business's own site:

1. the homepage (the address in the sheet);
2. the contact page, if the homepage links to one;
3. the about page - only to look for the owner's first name, and only
   when the homepage and contact page didn't name the owner.

The website signals (phone, form, booking, chat, 24/7 claims, reviews)
come from the homepage and contact page only. Email addresses come from
every page read. Directory and social sites are never visited, and a
contact or about link that forwards to another website is not followed.
"""

from __future__ import annotations

import re
from typing import Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit

from .contacts import find_owner_first_name, find_public_emails
from .domains import (
    classify_host,
    has_explicit_scheme,
    host_of,
    in_scope,
    is_ip_address,
    normalize_website,
    registrable_domain,
    site_scope,
)
from .fetcher import FetchResult, PoliteFetcher
from .html_page import Page, parse_page
from .models import Business, PageVisit, WebsiteCheck
from .signals import detect_signals, is_thin

STATUS_FOR_OUTCOME = {
    "ok": "ok",
    "robots_blocked": "robots_blocked",
    "directory": "directory",
    "directory_redirect": "directory_redirect",
    "left_site": "unreachable",
    "network_error": "unreachable",
    "too_many_redirects": "unreachable",
    "bad_url": "unreachable",
    "http_error": "http_error",
    "not_html": "not_html",
}

_FILE_RE = re.compile(r"\.(?:pdf|jpe?g|png|gif|svg|webp|docx?|xlsx?|zip|mp3|mp4|mov)$", re.IGNORECASE)

CONTACT_TEXT_RULES = (
    (re.compile(r"^contact(?:\s+us)?$", re.IGNORECASE), 100),
    (re.compile(r"\bcontact\b", re.IGNORECASE), 80),
    (re.compile(r"\bget\s+in\s+touch\b|\breach\s+(?:us|out)\b", re.IGNORECASE), 60),
    (re.compile(r"\b(?:free\s+)?(?:quote|estimate)s?\b", re.IGNORECASE), 40),
)
CONTACT_PATH_RULES = (
    (re.compile(r"/contact", re.IGNORECASE), 90),
    (re.compile(r"/(?:get-in-touch|reach-us)", re.IGNORECASE), 60),
    (re.compile(r"/(?:free-)?(?:quote|estimate)", re.IGNORECASE), 40),
)
ABOUT_TEXT_RULES = (
    (re.compile(r"^about(?:\s+us)?$", re.IGNORECASE), 100),
    (
        re.compile(
            r"\bmeet\s+(?:the|our)\s+(?:owners?|founders?|team)\b|\bour\s+(?:story|team|history)\b"
            r"|\bwho\s+we\s+are\b|\babout\s+(?:the\s+)?owner\b",
            re.IGNORECASE,
        ),
        90,
    ),
    (re.compile(r"^about\b", re.IGNORECASE), 80),
)
ABOUT_PATH_RULES = (
    (re.compile(r"/about", re.IGNORECASE), 85),
    (re.compile(r"/(?:our-story|meet-the-(?:owner|team)|our-team|team|who-we-are|owner|history)\b", re.IGNORECASE), 70),
)


def _page_key(url: str) -> Tuple[str, str, str]:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host, parts.path.rstrip("/") or "/", parts.query


def best_link(
    pages: Sequence[Page],
    scope: str,
    text_rules: Sequence[Tuple["re.Pattern[str]", int]],
    path_rules: Sequence[Tuple["re.Pattern[str]", int]],
    exclude: Iterable[str] = (),
) -> Optional[str]:
    """The on-site link that best matches the rules (None if nothing does)."""
    excluded = {_page_key(url) for url in exclude}
    best_score, best_url = 0, None
    for page in pages:
        for link in page.links:
            url = link.url
            if not url.lower().startswith(("http://", "https://")):
                continue
            if not in_scope(url, scope) or _FILE_RE.search(urlsplit(url).path) or _page_key(url) in excluded:
                continue
            text = " ".join(link.text.split())
            score = 0
            if len(text) <= 40:  # menu wording, not a sentence that happens to say "about"
                score = next((points for rule, points in text_rules if rule.search(text)), 0)
            path = urlsplit(url).path
            score = max(score, next((points for rule, points in path_rules if rule.search(path)), 0))
            if score > best_score:
                best_score, best_url = score, url
    return best_url


def find_contact_link(pages: Sequence[Page], scope: str, exclude: Iterable[str] = ()) -> Optional[str]:
    return best_link(pages, scope, CONTACT_TEXT_RULES, CONTACT_PATH_RULES, exclude)


def find_about_link(pages: Sequence[Page], scope: str, exclude: Iterable[str] = ()) -> Optional[str]:
    return best_link(pages, scope, ABOUT_TEXT_RULES, ABOUT_PATH_RULES, exclude)


def homepage_addresses(url: str, raw: str) -> List[str]:
    """Addresses to try for the homepage, in order.

    When the sheet says exactly "https://..." or "http://..." only that
    is tried. Otherwise, if the site can't be reached, the tool also tries
    the "www." version and plain http://, like a web browser would.
    """
    if has_explicit_scheme(raw):
        return [url]
    parts = urlsplit(url)
    host = parts.hostname or ""
    hosts = [host]
    if (
        not host.startswith("www.")
        and not is_ip_address(host)
        and classify_host(host).kind == "own"
        and registrable_domain(host) == host
    ):
        hosts.append("www." + host)
    rest = parts.path + ("?" + parts.query if parts.query else "")
    port = ":%d" % parts.port if parts.port else ""
    addresses = []
    for scheme in ("https", "http"):
        for name in hosts:
            addresses.append("%s://%s%s%s" % (scheme, name, port, rest))
    return addresses


def _fetch_homepage(fetcher: PoliteFetcher, url: str, raw: str) -> Tuple[FetchResult, List[PageVisit]]:
    visits: List[PageVisit] = []
    dead_hosts = set()
    result: Optional[FetchResult] = None
    for address in homepage_addresses(url, raw):
        host = host_of(address)
        if host in dead_hosts:
            continue
        result = fetcher.fetch(address)
        visits.append(PageVisit("homepage", address, result.outcome, result.detail))
        if result.outcome != "network_error":
            break
        if result.error_kind in ("dns", "timeout"):
            dead_hosts.add(host)  # no point trying http:// on a host that doesn't answer
    assert result is not None
    return result, visits


def _no_website(raw: str) -> WebsiteCheck:
    result = WebsiteCheck(status="no_website")
    if not raw:
        result.notes.append("No website listed in the sheet.")
    elif "@" in raw and "/" not in raw:
        result.notes.append("The website column holds an email address, not a website.")
    else:
        result.notes.append('No usable website address in the sheet ("%s").' % raw)
    return result


def check_website(business: Business, fetcher: PoliteFetcher, read_about_page: bool = True) -> WebsiteCheck:
    """Read the business's own website and collect everything it shows."""
    raw = (business.website or "").strip()
    url = normalize_website(raw)
    if url is None:
        return _no_website(raw)

    host = host_of(url)
    kind = classify_host(host, fetcher.never_visit)
    result = WebsiteCheck(start_url=url, platform=kind.platform)
    if kind.kind == "directory":
        result.status = "directory"
        result.notes.append(
            "The website listed is a directory or social media page (%s). The tool never visits those, "
            "so there is no website of their own to check." % host
        )
        return result

    home, visits = _fetch_homepage(fetcher, url, raw)
    result.pages.extend(visits)
    result.final_url = home.final_url
    if not home.ok:
        result.status = STATUS_FOR_OUTCOME.get(home.outcome, "error")
        result.notes.append("Website not read. %s" % home.detail)
        return result

    final_host = host_of(home.final_url)
    final_kind = classify_host(final_host, fetcher.never_visit)
    result.platform = final_kind.platform
    if site_scope(home.final_url) != site_scope(url):
        result.notes.append("The website forwards to %s." % final_host)

    homepage = parse_page(home.text, home.final_url, "homepage")
    scope = site_scope(home.final_url)
    signal_pages = [homepage]

    contact_url = find_contact_link([homepage], scope, exclude=[url, home.final_url])
    if contact_url:
        contact = fetcher.fetch(contact_url, stay_on_site=scope)
        result.pages.append(PageVisit("contact", contact_url, contact.outcome, contact.detail))
        if contact.ok:
            signal_pages.append(parse_page(contact.text, contact.final_url, "contact"))
        else:
            result.notes.append("Contact page not read. %s" % contact.detail)
    else:
        result.notes.append("No contact page link found, so only the homepage was checked.")

    signals = detect_signals(signal_pages, lambda link_url: in_scope(link_url, scope))
    for name, value in signals.items():
        setattr(result, name, value)
    if all(is_thin(page) for page in signal_pages):
        result.notes.append(
            "The site shows almost no text without JavaScript, so some answers are \"unknown\"."
        )

    text_pages = list(signal_pages)
    owner = find_owner_first_name(text_pages, business.name)
    if read_about_page and not owner.first_name and not owner.ambiguous:
        about_url = find_about_link(signal_pages, scope, exclude=[url, home.final_url] + [p.url for p in signal_pages])
        if about_url:
            about = fetcher.fetch(about_url, stay_on_site=scope)
            result.pages.append(PageVisit("about", about_url, about.outcome, about.detail))
            if about.ok:
                text_pages.append(parse_page(about.text, about.final_url, "about"))
                owner = find_owner_first_name(text_pages, business.name)
    result.owner_first_name = owner.first_name
    result.owner_evidence = owner.evidence
    if owner.note:
        result.notes.append(owner.note)

    own_domain = registrable_domain(final_host) if final_kind.kind == "own" and not is_ip_address(final_host) else ""
    emails = find_public_emails(text_pages, own_domain)
    result.public_email = emails.best
    result.public_email_url = emails.url if emails.best else ""
    result.other_emails = emails.others
    result.notes.extend(emails.notes)

    result.status = "ok"
    return result
