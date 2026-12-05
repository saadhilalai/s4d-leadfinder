"""Checking businesses from start to finish, several at a time."""

import _thread
import random
import threading
import time
from datetime import datetime

import pytest

from helpers import make_lead
from leadfinder.fetcher import PoliteFetcher
from leadfinder.fixtures import FixtureHttpClient, FixtureResolver
from leadfinder.models import Business, WebsiteCheck
from leadfinder.pipeline import (
    LeadChecker,
    check_all,
    failed_lead,
    finished_after_stop,
    pick_email_domain,
    user_agent,
)

NOW = datetime(2026, 12, 5, 14, 3)


def test_user_agent_says_who_is_visiting():
    assert user_agent() == (
        "S4D-LeadFinder/1.0.0 (business lead research; reads only the homepage, contact and about pages)")
    assert user_agent("https://www.example.test").endswith("; contact: https://www.example.test)")
    fetcher = PoliteFetcher(FixtureHttpClient({}), user_agent())
    assert fetcher.robot_name == "S4D-LeadFinder"  # the name robots.txt rules are matched against


# ------------------------------------------------------------ which email domain to check


def visited(start, final="", status="ok", platform="", public_email=""):
    return WebsiteCheck(status=status, start_url=start, final_url=final or start, platform=platform,
                        public_email=public_email)


@pytest.mark.parametrize(
    "website_cell, website, domain",
    [
        ("joes.test", visited("https://joes.test/"), "joes.test"),
        ("www.joes.test", visited("https://www.joes.test/"), "joes.test"),
        ("shop.joes.co.uk", visited("https://shop.joes.co.uk/"), "joes.co.uk"),
        # The site moved to another domain of theirs: the new one counts.
        ("oldjoes.test", visited("https://oldjoes.test/", "https://www.newjoes.test/"), "newjoes.test"),
        # The site couldn't be read, but the domain is still theirs.
        ("joes.test", visited("https://joes.test/", "", status="unreachable"), "joes.test"),
        ("joes.test", visited("https://joes.test/", status="robots_blocked"), "joes.test"),
        # The site sent us to Facebook (not followed): their own domain is still checked.
        ("joes.test", visited("https://joes.test/", "https://www.facebook.com/joes", status="directory_redirect"),
         "joes.test"),
        # A shared website-builder address, but they publish an email on their own domain.
        ("joes.wixsite.com/joes", visited("https://joes.wixsite.com/joes", platform="Wix",
                                          public_email="mike@joesplumbing.test"), "joesplumbing.test"),
        # An email address typed in the website column.
        ("info@joes.test", WebsiteCheck(status="no_website"), "joes.test"),
    ],
)
def test_email_domain_is_their_own(website_cell, website, domain):
    business = Business(2, "Joe's Plumbing", website_cell)
    assert pick_email_domain(business, website) == (domain, "", "")


@pytest.mark.parametrize(
    "website_cell, website, kind, says",
    [
        ("", WebsiteCheck(status="no_website"), "no_website", "No website listed"),
        ("joe@gmail.com", WebsiteCheck(status="no_website"), "no_website", "No website listed"),
        ("yelp.com/biz/joes", WebsiteCheck(status="directory", start_url="https://yelp.com/biz/joes"),
         "directory", "Only a directory or social media link is listed"),
        ("joes.wixsite.com/joes", visited("https://joes.wixsite.com/joes", platform="Wix",
                                          public_email="joesplumbing@gmail.com"),
         "no_own_domain", "shared Wix address and their email is a free gmail.com address"),
        ("joes.wixsite.com/joes", visited("https://joes.wixsite.com/joes", platform="Wix"),
         "no_own_domain", "shared Wix address and no email address on a domain of their own was found"),
        ("http://192.0.2.10/", visited("http://192.0.2.10/"),
         "no_own_domain", "Their website address has no domain name of their own"),
    ],
)
def test_no_domain_of_their_own_to_check(website_cell, website, kind, says):
    business = Business(2, "Joe's Plumbing", website_cell)
    domain, skip_kind, reason = pick_email_domain(business, website)
    assert (domain, skip_kind) == ("", kind)
    assert says in reason and reason.endswith(".")


def test_published_email_on_a_directory_domain_is_not_used():
    website = visited("https://joes.wixsite.com/joes", platform="Wix", public_email="joes@kudzu.com")
    business = Business(2, "Joe's Plumbing", "joes.wixsite.com/joes")
    assert pick_email_domain(business, website, never_visit=["kudzu.com"])[:2] == ("", "no_own_domain")


# ------------------------------------------------------------ checking one business


def demo_tools(fixtures_dir):
    client = FixtureHttpClient.from_manifest(fixtures_dir / "web" / "manifest.json")
    fetcher = PoliteFetcher(client, user_agent(), min_delay=0.0)
    return client, fetcher, FixtureResolver.from_dir(fixtures_dir / "dns")


def test_one_business_from_start_to_finish(fixtures_dir):
    _, fetcher, resolver = demo_tools(fixtures_dir)
    lead = LeadChecker(fetcher, resolver, now=lambda: NOW).check(
        Business(2, "Acme Plumbing", "acmeplumbing.test", "Plumbing", "Houston"))
    assert lead.website.status == "ok" and lead.email.status == "checked"
    assert lead.email.domain == "acmeplumbing.test"
    assert (lead.email_fix.label, lead.never_miss.label) == ("High", "High")
    assert lead.outreach.greeting == "Hi Mike,"
    assert lead.checked_at == "2026-12-05 14:03"
    assert lead.notes == []


def test_the_same_website_twice_is_read_only_once(fixtures_dir):
    client, fetcher, resolver = demo_tools(fixtures_dir)
    checker = LeadChecker(fetcher, resolver, now=lambda: NOW)
    first = checker.check(Business(2, "Acme Plumbing", "acmeplumbing.test"))
    pages_read = list(client.requests)
    second = checker.check(Business(5, "Acme Plumbing Katy", "https://acmeplumbing.test/"))
    assert client.requests == pages_read  # nothing fetched the second time
    assert second.notes == ["Same website as row 2, so it was read only once."]
    assert second.website.public_email == first.website.public_email == "info@acmeplumbing.test"
    # Each row gets its own copy of what was found.
    second.website.notes.append("changed")
    assert "changed" not in first.website.notes


def test_email_shown_on_another_domain_of_theirs_is_noted():
    client = FixtureHttpClient({
        "https://joes.test/robots.txt": {"body": "User-agent: *\nAllow: /\n"},
        "https://joes.test/": {"body": "<html><body><h1>Joe's Plumbing</h1>"
                                       "<a href='mailto:office@joesplumbing.test'>office@joesplumbing.test</a>"
                                       "</body></html>"},
    })
    resolver = FixtureResolver({"joes.test": {"MX": [[1, "smtp.google.com"]]}})
    checker = LeadChecker(PoliteFetcher(client, user_agent(), min_delay=0.0), resolver, now=lambda: NOW)
    lead = checker.check(Business(2, "Joe's Plumbing", "joes.test", "Plumbing", "Houston"))
    assert lead.website.public_email == "office@joesplumbing.test"
    assert lead.email.domain == "joes.test"
    assert ("Their website shows an email address on joesplumbing.test; the email settings checked are "
            "joes.test's.") in lead.email.notes


def test_an_unexpected_problem_only_affects_its_own_row(fixtures_dir):
    class BrokenResolver:
        def lookup(self, name, rdtype):
            raise RuntimeError("boom")

    _, fetcher, _ = demo_tools(fixtures_dir)
    lead = LeadChecker(fetcher, BrokenResolver(), now=lambda: NOW).check(
        Business(2, "Acme Plumbing", "acmeplumbing.test"))
    assert lead.notes == ["Something went wrong checking this row (RuntimeError: boom). Try it again."]
    assert (lead.email_fix.label, lead.never_miss.label) == ("Unknown", "Unknown")
    assert lead.outreach.first_line == "" and lead.checked_at == "2026-12-05 14:03"


# ------------------------------------------------------------ several at a time


def businesses(count):
    return [Business(row + 2, "Business %d" % row, "b%d.test" % row) for row in range(count)]


class FakeChecker:
    """Stands in for LeadChecker: takes a little while, then gives a lead."""

    def __init__(self, slow=None, fail=(), gate=None):
        self.slow = slow or (lambda business: random.uniform(0, 0.01))
        self.fail = set(fail)
        self.gate = gate
        self.started = []
        self.lock = threading.Lock()

    def now(self):
        return NOW

    def check(self, business):
        with self.lock:
            self.started.append(business.name)
        if business.name in self.fail:
            raise ValueError("odd row")
        if self.gate is not None and business.name in self.gate:
            self.gate[business.name]()
        time.sleep(self.slow(business))
        return make_lead(lead_business=business)


def run_in_background(function, seconds=10):
    """Run function in a thread; fail instead of hanging if it never ends."""
    outcome = {}

    def target():
        try:
            outcome["value"] = function()
        except BaseException as exc:  # handed back to the test
            outcome["error"] = exc

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(seconds)
    assert not thread.is_alive(), "it never finished"
    if "error" in outcome:
        raise outcome["error"]
    return outcome["value"]


def test_results_come_back_in_input_order():
    listed = businesses(30)
    seen = []
    leads = list(check_all(listed, FakeChecker(), workers=4, on_finished=lambda pos, lead: seen.append(pos)))
    assert [lead.business.row_number for lead in leads] == [business.row_number for business in listed]
    assert sorted(seen) == list(range(30))


def test_slow_first_row_does_not_change_the_order():
    listed = businesses(6)
    checker = FakeChecker(slow=lambda business: 0.2 if business.row_number == 2 else 0)
    finished_order = []
    leads = list(check_all(listed, checker, workers=3, on_finished=lambda pos, lead: finished_order.append(pos)))
    assert finished_order[0] != 0  # others finished first...
    assert [lead.business.row_number for lead in leads] == [2, 3, 4, 5, 6, 7]  # ...but the order is kept


def test_nothing_to_check():
    assert list(check_all([], FakeChecker())) == []


def test_a_failing_check_becomes_a_row_with_the_reason():
    listed = businesses(3)
    leads = run_in_background(lambda: list(check_all(listed, FakeChecker(fail={"Business 1"}), workers=2)))
    assert [lead.business.name for lead in leads] == ["Business 0", "Business 1", "Business 2"]
    assert leads[1].notes == ["Something went wrong checking this row (ValueError: odd row). Try it again."]
    assert leads[1].email_fix.label == "Unknown"


def test_a_progress_message_that_fails_does_not_stop_the_run():
    def broken_progress(position, lead):
        raise BrokenPipeError("the screen went away")

    leads = run_in_background(lambda: list(check_all(businesses(8), FakeChecker(), 3, broken_progress)))
    assert len(leads) == 8


def test_failed_lead_keeps_the_business():
    lead = failed_lead(Business(7, "Joe's", "joes.test"), OSError("disk full"), NOW)
    assert lead.business.row_number == 7 and lead.website.status == "error"
    assert lead.notes == ["Something went wrong checking this row (OSError: disk full). Try it again."]


# ------------------------------------------------------------ stopping with Ctrl+C


def test_ctrl_c_keeps_the_finished_rows_and_starts_nothing_new():
    gate = threading.Event()

    def press_ctrl_c_then_hang():
        _thread.interrupt_main()  # what Ctrl+C does
        gate.wait(5)

    listed = businesses(5)
    checker = FakeChecker(slow=lambda business: 0, gate={"Business 2": press_ctrl_c_then_hang})
    results = check_all(listed, checker, workers=1)
    got = []
    try:
        with pytest.raises(KeyboardInterrupt):
            try:
                for lead in results:
                    got.append(lead.business.name)
            except KeyboardInterrupt:
                got += [lead.business.name for lead in finished_after_stop(results)]
                raise
    finally:
        gate.set()
    assert got == ["Business 0", "Business 1"]
    time.sleep(0.2)  # give the helper time to (wrongly) pick up more work
    assert checker.started == ["Business 0", "Business 1", "Business 2"]


def test_rows_finished_while_you_were_busy_are_handed_back():
    gate = threading.Event()
    finished = {}
    second_done = threading.Event()

    def note(position, lead):
        finished[position] = lead
        if position == 1:
            second_done.set()

    listed = businesses(5)
    checker = FakeChecker(slow=lambda business: 0, gate={"Business 2": lambda: gate.wait(5)})
    results = check_all(listed, checker, workers=1, on_finished=note)
    try:
        first = next(results)
        assert second_done.wait(5)
        # Ctrl+C while the caller was busy saving "first": the next finished row still comes back.
        later = finished_after_stop(results)
    finally:
        gate.set()
    assert first.business.name == "Business 0"
    assert [lead.business.name for lead in later] == ["Business 1"]
    assert finished_after_stop(results) == []  # nothing more, and asking again is harmless


def test_finished_after_stop_on_a_completed_run_is_empty():
    results = check_all(businesses(2), FakeChecker(), workers=2)
    assert len(list(results)) == 2
    assert finished_after_stop(results) == []
