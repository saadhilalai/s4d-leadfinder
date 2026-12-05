"""Opening lines and subject lines, and the writing rules they must follow."""

import itertools
import re

import pytest

from helpers import business, email, site
from leadfinder import outreach as outreach_module
from leadfinder.emailcheck import check_email, skipped_email_check
from leadfinder.fetcher import PoliteFetcher
from leadfinder.fit import email_fix_fit, never_miss_fit
from leadfinder.fixtures import FixtureHttpClient
from leadfinder.models import Business, EmailCheck, Fit, Outreach
from leadfinder.outreach import (
    check_copy,
    claim_phrase,
    compose_outreach,
    display_name,
    email_fix_line,
    general_line,
    never_miss_line,
    pick_angle,
    spam_allowed,
    trade_words,
    write_outreach,
)
from leadfinder.website import check_website


def lines_for(lead, website, check):
    email_fix, never_miss = email_fix_fit(check, website), never_miss_fit(lead, website)
    return compose_outreach(lead, website, check, email_fix, never_miss)


# --------------------------------------------------------------------- the Email Fix line


def test_the_example_line_from_the_brief():
    check = email(dmarc="none", domain="yourcompany.com")
    assert email_fix_line(check) == (
        "Right now anyone can send an email that looks like it came from yourcompany.com. It's a quick fix."
    )


@pytest.mark.parametrize(
    "settings, line",
    [
        (dict(dmarc="none", spf="broken", kind="typo"),
         "Right now anyone can send an email that looks like it came from joes.test. There's also a small typo "
         "in your email settings, so your own emails can land in spam. Both are quick fixes."),
        (dict(dmarc="none", spf="missing"),
         "Right now anyone can send an email that looks like it came from joes.test. A basic email setting is "
         "also missing, so your own emails can land in spam. Both are quick fixes."),
        (dict(spf="missing"),
         "The email settings for joes.test are missing a basic piece, so your emails can land in spam. "
         "It's a quick fix."),
        (dict(spf="broken", kind="typo"),
         "There's a small typo in the email settings for joes.test, so your emails can land in spam. "
         "It's a quick fix."),
        (dict(spf="broken", kind="multiple"),
         "The email settings for joes.test clash with each other, so your emails can land in spam. "
         "It's a quick fix."),
        (dict(spf="broken", kind="too_many_lookups"),
         "The email settings for joes.test are too long for inboxes to check, so your emails can land in spam. "
         "It's a quick fix."),
        (dict(spf="broken", kind="include_missing"),
         "There's a mistake in the email settings for joes.test, so your emails can land in spam. "
         "It's a quick fix."),
        (dict(dmarc="watching"),
         "The protection against fake emails for joes.test is only set to watch, so it doesn't stop them yet. "
         "It's a quick fix."),
        (dict(dmarc="watching", pct=0),
         "The protection against fake emails for joes.test is only set to watch, so it doesn't stop them yet. "
         "It's a quick fix."),
        (dict(dmarc="on", pct=50),
         "The protection against fake emails for joes.test is only partly switched on. It's a quick fix."),
        (dict(dmarc="watching", spf="broken", kind="multiple"),
         "The protection against fake emails for joes.test is only set to watch, so it doesn't stop them yet. "
         "Your email settings also clash with each other, so your own emails can land in spam. "
         "Both are quick fixes."),
        (dict(anyone=True),
         "Right now the email settings for joes.test approve anyone who sends email in your name. "
         "It's a quick fix."),
        # Nothing to fix.
        (dict(), ""),
        (dict(dkim="not_confirmed"), ""),
        # No email on the domain: don't talk about their emails landing in spam.
        (dict(dmarc="none", spf="missing", mx="none"),
         "Right now anyone can send an email that looks like it came from joes.test. It's a quick fix."),
        (dict(spf="missing", mx="null_mx"), ""),
    ],
)
def test_email_fix_line(settings, line):
    assert email_fix_line(email(**settings)) == line


def test_spam_is_only_allowed_when_spf_is_missing_or_broken_and_they_use_email():
    assert spam_allowed(email(spf="missing"))
    assert spam_allowed(email(spf="broken", kind="typo"))
    assert not spam_allowed(email(spf="ok"))
    assert not spam_allowed(email(spf="ok", anyone=True))
    assert not spam_allowed(email(spf="error"))
    assert not spam_allowed(email(spf="missing", mx="none"))
    assert spam_allowed(email(spf="missing", mx="none"), site(public_email="office@joes.test"))
    assert not spam_allowed(skipped_email_check("no_website", "No website."))
    assert not spam_allowed(None)


def test_no_email_line_when_email_was_not_checked():
    assert email_fix_line(skipped_email_check("no_own_domain", "Shared addresses only.")) == ""
    assert email_fix_line(EmailCheck(domain="gone.test", status="domain_not_found")) == ""


# --------------------------------------------------------------------- the Never Miss a Job line


@pytest.mark.parametrize(
    "quote, phrase",
    [
        ("24/7 Emergency Plumbing in Houston", "24/7 service"),
        ("Open 24 hours, 7 days a week", "24/7 service"),
        ("24-Hour Emergency Electrician in Pearland", "24-hour service"),
        ("Technicians available 24 hours", "24-hour service"),
        ("Round-the-clock service", "round-the-clock service"),
        ("We never close", "round-the-clock service"),
        ("Call us day or night", "service day or night"),
        ("Evenings & weekends available.", "evening and weekend service"),
        ("Nights and weekends", "night and weekend service"),
        ("Weekends & holidays too", "weekend and holiday service"),
        ("After-hours calls welcome", "after-hours service"),
        ("Call 713-555-0124 after hours", "after-hours service"),  # the 24 in a phone number is not a claim
    ],
)
def test_claim_phrase(quote, phrase):
    assert claim_phrase(quote) == phrase


@pytest.mark.parametrize(
    "website, line",
    [
        (site(after_hours="24/7 Emergency Plumbing", emergency="24/7 Emergency Plumbing"),
         "I saw that Joe's Plumbing offers 24/7 service. We can make sure every call gets answered, "
         "even when you're busy on a job."),
        (site(emergency="Emergency repairs"),
         "I saw that Joe's Plumbing handles emergency calls. We can make sure every one gets answered, "
         "even when you're busy on a job."),
        (site(booking="Housecall Pro booking"),
         "I saw you already take bookings online. We can do the same for phone calls, so callers can book "
         "even when you can't pick up."),
        (site(),
         "When someone calls Joe's Plumbing and you can't get to the phone, we can make sure the call still "
         "gets answered."),
        # Nothing read from the website: no claims about it.
        (site("robots_blocked"),
         "When someone calls Joe's Plumbing and you can't get to the phone, we can make sure the call still "
         "gets answered."),
    ],
)
def test_never_miss_line(website, line):
    assert never_miss_line(business(), website) == line


def test_no_never_miss_line_when_it_is_not_a_fit():
    assert never_miss_line(business(), site(), Fit(5, "Not a fit", "Has a call center.")) == ""


# --------------------------------------------------------------------- names, trades and the general line


@pytest.mark.parametrize(
    "name, shown",
    [
        ("Acme Plumbing, LLC", "Acme Plumbing"),
        ("Acme Plumbing L.L.C.", "Acme Plumbing"),
        ("Bayou Comfort Inc.", "Bayou Comfort"),
        ("Smith & Sons Co.", "Smith & Sons"),
        ("Gulf Coast Electric, Inc., LLC", "Gulf Coast Electric"),
        ("  Joe's   Plumbing ", "Joe's Plumbing"),
        ("ACME PLUMBING", "ACME PLUMBING"),  # written as the sheet has it
        ("Co-Op Cleaning", "Co-Op Cleaning"),
    ],
)
def test_display_name(name, shown):
    assert display_name(name) == shown


@pytest.mark.parametrize(
    "niche, words",
    [
        ("Plumbing", "plumbing"),
        ("Plumbers", "plumbing"),
        ("Electrician", "electrical"),
        ("HVAC", "HVAC"),
        ("A/C Repair", "A/C repair"),
        ("Heating & Air", "heating & air"),
        ("Pest Control", "pest control"),
        ("Roofing Contractors", "roofing"),
        ("Cleaning Services", "cleaning"),
        ("", ""),
    ],
)
def test_trade_words(niche, words):
    assert trade_words(niche) == words


@pytest.mark.parametrize(
    "niche, city, line",
    [
        ("Plumbers", "Houston", "I came across Joe's Plumbing while looking at plumbing companies in Houston."),
        ("HVAC", "Katy", "I came across Joe's Plumbing while looking at HVAC companies in Katy."),
        ("", "Houston", "I came across Joe's Plumbing while looking at local companies in Houston."),
        ("Plumbing", "", "I came across Joe's Plumbing while looking at local plumbing companies."),
        ("", "", "I came across Joe's Plumbing and wanted to reach out."),
    ],
)
def test_general_line(niche, city, line):
    assert general_line(business(niche=niche, city=city)) == line


@pytest.mark.parametrize(
    "email_fix, never_miss, angle",
    [
        ((100, "High"), (100, "High"), "email_fix"),  # a tie goes to the checked email facts
        ((50, "Medium"), (75, "High"), "never_miss"),
        ((25, "Low"), (None, "Unknown"), "email_fix"),
        ((None, "Unknown"), (40, "Low"), "never_miss"),
        ((0, "Not a fit"), (10, "Not a fit"), "general"),
        ((None, "Unknown"), (None, "Unknown"), "general"),
    ],
)
def test_pick_angle(email_fix, never_miss, angle):
    assert pick_angle(Fit(*email_fix, reason=""), Fit(*never_miss, reason="")) == angle


def test_greeting_uses_the_owner_name_only_when_the_site_states_it():
    with_owner = lines_for(business(), site(owner="Mike"), email(dmarc="none"))
    without_owner = lines_for(business(), site(), email(dmarc="none"))
    assert with_owner.greeting == "Hi Mike,"
    assert without_owner.greeting == "Hi there,"


def test_subject_lines():
    about_email = lines_for(business(), site(), email(dmarc="none", spf="missing"))
    assert about_email.angle == "email_fix"
    assert about_email.subject_line == "Quick question about your joes.test email"
    calls = lines_for(business(name="Joe's Plumbing, LLC"), site(), email())
    assert calls.angle == "never_miss"
    assert calls.subject_line == "Quick question about calls to Joe's Plumbing"
    nothing = lines_for(business(niche="Landscaping"), site(phone=False, booking="Jobber booking",
                                                            chat="Podium chat", answering="Call center"), email())
    assert nothing.angle == "general"
    assert nothing.subject_line == "Quick question for Joe's Plumbing"
    assert nothing.first_line == "I came across Joe's Plumbing while looking at landscaping companies in Houston."


# --------------------------------------------------------------------- the rule checker


def make(first_line="", subject="Quick question for Joe's Plumbing"):
    return Outreach("general", "Hi there,", first_line, "", "", subject)


@pytest.mark.parametrize(
    "first_line, subject, check, problem",
    [
        ("We can set up DKIM for you.", "Quick question", email(), 'first line mentions "dkim"'),
        ("Your emails have no signature.", "Quick question", email(), 'first line mentions "signature"'),
        ("", "Your emails land in spam", email(spf="missing"), 'subject line uses the word "spam"'),
        ("Your emails can land in spam.", "Quick question", email(), 'first line says "spam" but SPF is not missing or broken'),
        ("Your emails can land in spam.", "Quick question", email(dmarc="none"), 'first line says "spam" but SPF is not missing or broken'),
        ("Hackers can use your name.", "Quick question", email(), 'first line uses the scare word "hack"'),
        ("Don't wait until it's too late.", "Quick question", email(), 'first line uses the scare word "too late"'),
        ("Most owners miss 30% of calls.", "Quick question", email(), "first line contains a number"),
        ("We answer every call!", "Quick question", email(), "first line uses an exclamation mark"),
        ("Your DMARC is missing.", "Quick question", email(), 'first line uses the tech word "DMARC"'),
        ("Your domain has no SPF record.", "Quick question", email(), 'first line uses the tech word "domain"'),
        (" ".join(["word"] * 26) + ".", "Quick question", email(), "first line has a sentence over 25 words"),
    ],
)
def test_check_copy_catches_each_rule(first_line, subject, check, problem):
    assert problem in check_copy(make(first_line, subject), business(), site(), check)


def test_check_copy_lets_their_own_words_through():
    lead = business(name="Signature Plumbing 24/7", niche="Plumbing", city="Houston")
    text = make("I came across Signature Plumbing 24/7 while looking at plumbing companies in Houston.",
                "Quick question for Signature Plumbing 24/7")
    assert check_copy(text, lead, site(), email()) == []
    # ...but only as whole words: a one-letter name can't hide "spam".
    assert check_copy(make("", "S spam"), business(name="S"), site(), email(spf="missing")) == [
        'subject line uses the word "spam"'
    ]


def test_rule_breaking_text_is_never_handed_over(monkeypatch):
    monkeypatch.setattr(outreach_module, "email_fix_line", lambda check, website=None: "Set up DKIM now!")
    lead, website, check = business(), site(), email(dmarc="none")
    written = write_outreach(lead, website, check, email_fix_fit(check, website), never_miss_fit(lead, website))
    assert written.angle == "general"
    assert written.first_line == general_line(lead)
    assert written.first_line_email_fix == ""
    assert check_copy(written, lead, website, check) == []


# --------------------------------------------------------------------- every combination


SPF_CASES = [("ok", "", False), ("ok", "", True), ("missing", "", False), ("broken", "typo", False),
             ("broken", "multiple", False), ("broken", "syntax", False), ("broken", "too_many_lookups", False),
             ("broken", "include_missing", False), ("broken", "malformed", False), ("broken", "loop", False),
             ("error", "", False)]
DMARC_CASES = [("none", None), ("watching", 100), ("watching", 0), ("on", 100), ("on", 50), ("on", 1), ("error", None)]
MX_CASES = ["found", "none", "null_mx", "error"]
WEBSITES = [
    site("no_website"),
    site("robots_blocked"),
    site(),
    site(after_hours="24/7 Emergency Plumbing", emergency="24/7 Emergency Plumbing", owner="Mike"),
    site(after_hours="Evenings & weekends available."),
    site(emergency="Emergency service"),
    site(booking="Jobber booking", public_email="office@joes.test"),
    site(phone=False, booking="Jobber booking", chat="Podium chat", answering="Call center"),
    site(phone=None, form=None, booking=None, chat="Tidio chat", after_hours=None),
]
LEADS = [
    business("Acme Plumbing, LLC", "Plumbing", "Houston"),
    business("Signature Plumbing", "Plumbers", "Katy"),
    business("A1 Locksmith 24/7", "Locksmith", "Houston"),
    business("S", "HVAC", ""),
    business("Bob's Painting", "", ""),
]
OTHER_CHECKS = [
    skipped_email_check("no_own_domain", "Shared addresses only."),
    skipped_email_check("no_website", "No website listed in the sheet."),
    EmailCheck(domain="joes.test", status="domain_not_found"),
    EmailCheck(domain="joes.test", status="lookup_failed"),
]


def all_email_checks():
    for (spf, kind, anyone), (dmarc, pct), mx in itertools.product(SPF_CASES, DMARC_CASES, MX_CASES):
        yield email(spf=spf, kind=kind, anyone=anyone, dmarc=dmarc, pct=pct, mx=mx)
    yield from OTHER_CHECKS


def test_every_combination_follows_the_writing_rules():
    failures = []
    count = 0
    for check in all_email_checks():
        for lead, website in itertools.product(LEADS, WEBSITES):
            count += 1
            email_fix, never_miss = email_fix_fit(check, website), never_miss_fit(lead, website)
            written = compose_outreach(lead, website, check, email_fix, never_miss)
            texts = [written.greeting, written.first_line, written.first_line_email_fix,
                     written.first_line_never_miss, written.subject_line]
            own_name = re.compile(re.escape(lead.name), re.IGNORECASE)
            plain = [own_name.sub("", text).lower() for text in texts]
            problems = check_copy(written, lead, website, check)
            if any("spam" in text for text in plain) and not spam_allowed(check, website):
                problems.append("says spam without a missing or broken SPF")
            if "spam" in plain[-1]:
                problems.append("spam in the subject line")
            if any("dkim" in text or "signature" in text for text in plain):
                problems.append("mentions DKIM or signature")
            if email_fix.label in ("High", "Medium", "Low") and not written.first_line_email_fix:
                problems.append("an Email Fix lead without an Email Fix line")
            if never_miss.label != "Not a fit" and not written.first_line_never_miss:
                problems.append("a Never Miss lead without a Never Miss line")
            if written.angle == "email_fix" and written.first_line != written.first_line_email_fix:
                problems.append("the first line is not the Email Fix line")
            if written.angle == "never_miss" and written.first_line != written.first_line_never_miss:
                problems.append("the first line is not the Never Miss line")
            if written != write_outreach(lead, website, check, email_fix, never_miss):
                problems.append("the safety net had to step in")
            if problems:
                failures.append((lead.name, website.status, check, written, problems))
    assert count > 2000
    assert failures == []


# --------------------------------------------------------------------- the demo businesses


@pytest.fixture
def fetcher(fixtures_dir, clock):
    client = FixtureHttpClient.from_manifest(fixtures_dir / "web" / "manifest.json")
    return PoliteFetcher(client, "S4D-LeadFinder/1.0 (+test)", min_delay=2.0, clock=clock.time, sleep=clock.sleep)


def demo(name, website, niche, dns, fetcher):
    lead = Business(2, name, website, niche, "Houston")
    found = check_website(lead, fetcher)
    return lines_for(lead, found, check_email(website.replace("www.", ""), dns))


def test_demo_plumber_with_an_spf_typo_and_no_fake_email_protection(dns, fetcher):
    written = demo("Acme Plumbing", "acmeplumbing.test", "Plumbing", dns, fetcher)
    assert written.greeting == "Hi Mike,"
    assert written.angle == "email_fix"
    assert written.first_line == (
        "Right now anyone can send an email that looks like it came from acmeplumbing.test. There's also a "
        "small typo in your email settings, so your own emails can land in spam. Both are quick fixes."
    )
    assert written.subject_line == "Quick question about your acmeplumbing.test email"
    assert written.first_line_never_miss.startswith("I saw that Acme Plumbing offers 24/7 service.")


def test_demo_electrician_leads_with_calls(dns, fetcher):
    written = demo("Gulf Coast Electric", "gulfcoastelectric.test", "Electrician", dns, fetcher)
    assert written.angle == "never_miss"
    assert written.first_line == (
        "I saw that Gulf Coast Electric offers 24-hour service. We can make sure every call gets answered, "
        "even when you're busy on a job."
    )
    assert written.first_line_email_fix == (
        "The protection against fake emails for gulfcoastelectric.test is only set to watch, so it doesn't "
        "stop them yet. It's a quick fix."
    )


def test_demo_domain_that_takes_no_email_and_is_protected(dns, fetcher):
    written = demo("Nullmail Handyman", "nullmailhandyman.test", "Handyman", dns, fetcher)
    assert written.first_line_email_fix == ""
    assert written.greeting == "Hi Tom,"
