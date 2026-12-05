"""Checking businesses from start to finish.

For each business: read its own website (homepage, contact page and, if
needed, the about page), check the email settings of its domain (public
DNS records only), score both offers and write the opening lines.

Several businesses are checked at the same time, but each website only
ever gets one page at a time, with a pause between pages. Results come
back in the order of the input file. Nothing is ever sent to anyone.
"""

from __future__ import annotations

import copy
import queue
import threading
from datetime import datetime
from typing import Callable, Dict, Generator, Iterable, List, Optional, Sequence, Tuple

from . import __version__
from .dkim import DEFAULT_SELECTORS
from .dns_client import Resolver
from .domains import classify_host, host_of, is_free_email_domain, is_ip_address, normalize_website, registrable_domain
from .emailcheck import check_email, skipped_email_check
from .fetcher import PoliteFetcher
from .fit import email_fix_fit, never_miss_fit
from .models import Business, EmailCheck, Fit, Lead, Outreach, WebsiteCheck
from .outreach import write_outreach
from .website import check_website

ROBOT_NAME = "S4D-LeadFinder"


def user_agent(contact: str = "") -> str:
    """The name the tool gives itself on every website it visits."""
    about = "business lead research; reads only the homepage, contact and about pages"
    if contact:
        about += "; contact: %s" % contact
    return "%s/%s (%s)" % (ROBOT_NAME, __version__, about)


def _domain_of_address(address: str) -> str:
    if "@" not in address:
        return ""
    return address.rsplit("@", 1)[1].strip().strip(".").lower()


def _own_domain(domain: str, never_visit: Iterable[str]) -> bool:
    return (
        "." in domain
        and not is_ip_address(domain)
        and not is_free_email_domain(domain)
        and classify_host(domain, never_visit).kind == "own"
    )


def pick_email_domain(
    business: Business, website: WebsiteCheck, never_visit: Iterable[str] = ()
) -> Tuple[str, str, str]:
    """Which domain's email settings to check.

    Returns (domain, "", "") to check a domain, or ("", skip_kind,
    reason) when there is no domain of their own:

    * their website's domain (the new one, if the site moved to another
      domain of theirs);
    * for a website on a shared builder address (Wix, Squarespace...):
      the domain of the email address published on it, if that domain
      is their own (not Gmail, Yahoo and the like);
    * when the website column holds an email address instead of a
      website: that address's domain, if it is their own.
    """
    never_visit = tuple(never_visit)
    if website.status == "no_website":
        raw = (business.website or "").strip()
        domain = _domain_of_address(raw) if "/" not in raw else ""
        if domain and _own_domain(domain, never_visit):
            return domain, "", ""
        return "", "no_website", "No website listed, so there's no email domain to check."
    if website.status == "directory":
        return "", "directory", (
            "Only a directory or social media link is listed, so there's no email domain of their own to check."
        )

    final_host = host_of(website.final_url) if website.loaded else ""
    for host in (final_host, host_of(website.start_url)):
        if host and not is_ip_address(host) and classify_host(host, never_visit).kind == "own":
            return registrable_domain(host), "", ""

    email_domain = _domain_of_address(website.public_email)
    if email_domain and _own_domain(email_domain, never_visit):
        return email_domain, "", ""
    if website.platform:
        where = "Their website is on a shared %s address" % website.platform
    else:
        where = "Their website address has no domain name of their own"
    if email_domain and is_free_email_domain(email_domain):
        return "", "no_own_domain", (
            "%s and their email is a free %s address, so there's no domain of their own to fix."
            % (where, email_domain)
        )
    return "", "no_own_domain", (
        "%s and no email address on a domain of their own was found, so there's nothing to check." % where
    )


class LeadChecker:
    """Checks one business at a time; safe to use from several threads."""

    def __init__(
        self,
        fetcher: PoliteFetcher,
        resolver: Resolver,
        read_about_page: bool = True,
        dkim_selectors: Sequence[str] = DEFAULT_SELECTORS,
        now: Callable[[], datetime] = datetime.now,
    ):
        self.fetcher = fetcher
        self.resolver = resolver
        self.read_about_page = read_about_page
        self.dkim_selectors = tuple(dkim_selectors)
        self.now = now
        self._sites: Dict[str, Tuple[int, WebsiteCheck]] = {}
        self._site_locks: Dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def _site_lock(self, key: str) -> threading.Lock:
        with self._guard:
            return self._site_locks.setdefault(key, threading.Lock())

    def website(self, business: Business) -> Tuple[WebsiteCheck, Optional[int]]:
        """The website check, and the earlier row with the same website (read only once)."""
        key = normalize_website(business.website)
        if key is None:
            return check_website(business, self.fetcher, self.read_about_page), None
        with self._site_lock(key):
            if key not in self._sites:
                self._sites[key] = (business.row_number, check_website(business, self.fetcher, self.read_about_page))
                return copy.deepcopy(self._sites[key][1]), None
            first_row, found = self._sites[key]
            return copy.deepcopy(found), first_row

    def email(self, business: Business, website: WebsiteCheck) -> EmailCheck:
        domain, skip_kind, reason = pick_email_domain(business, website, self.fetcher.never_visit)
        if not domain:
            return skipped_email_check(skip_kind, reason)
        result = check_email(domain, self.resolver, self.dkim_selectors)
        published = _domain_of_address(website.public_email)
        if published and published != domain and _own_domain(published, self.fetcher.never_visit):
            result.notes.append(
                "Their website shows an email address on %s; the email settings checked are %s's." % (published, domain)
            )
        return result

    def check(self, business: Business) -> Lead:
        notes: List[str] = []
        try:
            website, same_as = self.website(business)
            if same_as is not None:
                notes.append("Same website as row %d, so it was read only once." % same_as)
            email = self.email(business, website)
            email_fix, never_miss = email_fix_fit(email, website), never_miss_fit(business, website)
            outreach = write_outreach(business, website, email, email_fix, never_miss)
        except Exception as exc:  # one odd row must never stop the whole run
            return failed_lead(business, exc, self.now())
        return Lead(business, website, email, email_fix, never_miss, outreach, _stamp(self.now()), notes)


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M")


def failed_lead(business: Business, exc: BaseException, moment: datetime) -> Lead:
    """A row that couldn't be checked, kept in the results with the reason."""
    reason = "Something went wrong checking this row (%s: %s). Try it again." % (type(exc).__name__, exc)
    return Lead(
        business=business,
        website=WebsiteCheck(status="error"),
        email=EmailCheck(status="lookup_failed", domain=""),
        email_fix=Fit(None, "Unknown", "Not checked: something went wrong."),
        never_miss=Fit(None, "Unknown", "Not checked: something went wrong."),
        outreach=Outreach("general", "Hi there,", "", "", "", ""),
        checked_at=_stamp(moment),
        notes=[reason],
    )


def check_all(
    businesses: Sequence[Business],
    checker: LeadChecker,
    workers: int = 4,
    on_finished: Optional[Callable[[int, Lead], None]] = None,
) -> Generator[Lead, None, None]:
    """Check every business, a few at a time, and yield the leads in input order.

    on_finished(position, lead) is called as each one finishes (in any
    order), for progress messages.

    If the run is stopped (Ctrl+C), no new business is started. The
    leads already finished that come next in input order are still
    handed back, then the stop goes on to the caller. So the leads
    handed back are always the first ones of the list, and the run can
    be picked up again from the first business missing. A stop that
    lands while the caller is busy with a lead can be passed back in
    with finished_after_stop(). The helper threads never write anything,
    so they can simply be left behind when the program ends.
    """
    jobs: "queue.Queue[Tuple[int, Business]]" = queue.Queue()
    for position, business in enumerate(businesses):
        jobs.put((position, business))
    results: Dict[int, Lead] = {}
    finished = threading.Condition()
    stop = threading.Event()

    def work() -> None:
        while not stop.is_set():
            try:
                position, business = jobs.get_nowait()
            except queue.Empty:
                return
            try:
                lead = checker.check(business)
            except Exception as exc:  # check() already catches problems; this is a last safety net
                lead = failed_lead(business, exc, checker.now())
            with finished:
                results[position] = lead
                finished.notify_all()
            if on_finished is not None and not stop.is_set():
                try:
                    on_finished(position, lead)
                except Exception:  # a progress message that can't be shown must not stop the run
                    pass

    helpers = [
        threading.Thread(target=work, name="lead-checker-%d" % (number + 1), daemon=True)
        for number in range(max(1, min(workers, len(businesses))))
    ]
    next_up = 0
    try:
        for helper in helpers:
            helper.start()
        while next_up < len(businesses):
            with finished:
                while next_up not in results:
                    if not any(helper.is_alive() for helper in helpers):
                        # Every helper has stopped (it shouldn't happen): finish here.
                        work()
                        results.setdefault(next_up, failed_lead(
                            businesses[next_up], RuntimeError("the check stopped unexpectedly"), checker.now()))
                        break
                    finished.wait(timeout=0.5)  # wakes up often, so Ctrl+C is noticed at once
                lead = results.pop(next_up)
            next_up += 1
            yield lead
    except KeyboardInterrupt:
        stop.set()
        ready: List[Lead] = []
        with finished:
            while next_up in results:
                ready.append(results.pop(next_up))
                next_up += 1
        for lead in ready:
            yield lead
        raise
    finally:
        stop.set()


def finished_after_stop(leads: Generator[Lead, None, None]) -> List[Lead]:
    """After Ctrl+C: the leads from check_all() that were finished but not handed back yet.

    Use it when the stop came while your own code was busy with a lead
    (saving it, for example), so check_all() didn't see it. It is safe
    to use in every case: when check_all() has already handed everything
    back, it returns an empty list.
    """
    found: List[Lead] = []
    try:
        found.append(leads.throw(KeyboardInterrupt()))
        for lead in leads:
            found.append(lead)
    except (KeyboardInterrupt, StopIteration):
        pass
    return found
