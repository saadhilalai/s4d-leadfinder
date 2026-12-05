"""Fit scores for the Email Fix and for Never Miss a Job."""

import itertools

import pytest

from helpers import business, email, site
from leadfinder.emailcheck import check_email, skipped_email_check
from leadfinder.fetcher import PoliteFetcher
from leadfinder.fit import email_fix_fit, is_urgent_trade, label_for, never_miss_fit, uses_email
from leadfinder.fixtures import FixtureHttpClient
from leadfinder.models import Business, EmailCheck
from leadfinder.website import check_website


@pytest.mark.parametrize(
    "score, label",
    [(100, "High"), (70, "High"), (69, "Medium"), (45, "Medium"), (44, "Low"), (20, "Low"),
     (19, "Not a fit"), (0, "Not a fit"), (None, "Unknown")],
)
def test_labels(score, label):
    assert label_for(score) == label


# --------------------------------------------------------------------- Email Fix


@pytest.mark.parametrize(
    "settings, score, label, says",
    [
        # Nothing stops fake emails; everything else is fine.
        (dict(dmarc="none"), 70, "High",
         ["No fake-email protection (DMARC): anyone can send email that looks like it came from joes.test.",
          "They use email on this domain (Google Workspace)."]),
        (dict(dmarc="none", spf="broken", kind="typo"), 100, "High",
         ["(probably a typo of 'include').", "Their own emails can land in spam."]),
        (dict(dmarc="none", spf="missing"), 100, "High", ["No approved-senders list (SPF)."]),
        (dict(dmarc="watching"), 50, "Medium", ["only set to watch"]),
        (dict(dmarc="watching", pct=0), 50, "Medium", ["only set to watch"]),
        (dict(dmarc="on", pct=50), 35, "Low", ["only switched on for part of their email (50%)"]),
        (dict(spf="missing"), 45, "Medium", ["No approved-senders list (SPF). Their own emails can land in spam."]),
        (dict(spf="broken", kind="multiple"), 45, "Medium", ["there are 2 SPF records"]),
        (dict(anyone=True), 40, "Low", ["ends in '+all'"]),
        # Already protected.
        (dict(), 0, "Not a fit", ["Already protected: fake emails are blocked"]),
        (dict(mx="null_mx"), 0, "Not a fit", ["Already protected, and the domain says it takes no email."]),
        # Domains that take no email: fake emails still matter, but less.
        (dict(mx="null_mx", dmarc="none"), 25, "Low", ["The domain says it takes no email"]),
        (dict(mx="none", dmarc="none", spf="missing"), 40, "Low", ["No email is set up on this domain"]),
        (dict(mx="error", dmarc="none"), 55, "Medium", ["No fake-email protection"]),
        # A lookup failed: say so instead of guessing.
        (dict(dmarc="error"), None, "Unknown", ["Couldn't check the fake-email protection (DMARC)."]),
        (dict(spf="error"), None, "Unknown", ["Couldn't check the approved-senders list (SPF)."]),
        (dict(spf="error", dmarc="none"), 70, "High", ["Couldn't check the approved-senders list (SPF)."]),
    ],
)
def test_email_fix_fit(settings, score, label, says):
    fit = email_fix_fit(email(**settings))
    assert (fit.score, fit.label) == (score, label)
    for words in says:
        assert words in fit.reason


def test_spam_is_only_mentioned_when_they_use_email_on_the_domain():
    assert "spam" not in email_fix_fit(email(mx="none", dmarc="none", spf="missing")).reason
    assert "spam" not in email_fix_fit(email(mx="null_mx", spf="broken", kind="typo")).reason
    assert "spam" in email_fix_fit(email(spf="broken", kind="typo")).reason
    for settings in (dict(), dict(dmarc="none"), dict(dmarc="watching"), dict(anyone=True)):
        assert "spam" not in email_fix_fit(email(**settings)).reason


def test_published_address_on_the_domain_counts_as_using_email():
    check = email(mx="none", dmarc="none", spf="missing")
    assert uses_email(check, site(public_email="Info@Joes.test"))
    assert not uses_email(check, site(public_email="joesplumbing@gmail.com"))
    fit = email_fix_fit(check, site(public_email="info@joes.test"))
    assert fit.score == 100
    assert "They use email on this domain (they publish info@joes.test)." in fit.reason


def test_other_mail_server_is_named_plainly():
    check = email(dmarc="none", provider="Other (mail.joes.test)")
    check.mx.hosts = ["mail.joes.test"]
    assert "They use email on this domain (mail goes to mail.joes.test)." in email_fix_fit(check).reason


SETTINGS = [
    dict(spf=spf, kind=kind, anyone=anyone, dmarc=dmarc, pct=pct, mx=mx)
    for (spf, kind, anyone), (dmarc, pct), mx in itertools.product(
        [("ok", "", False), ("ok", "", True), ("missing", "", False), ("broken", "typo", False),
         ("broken", "multiple", False), ("error", "", False)],
        [("none", None), ("watching", 100), ("watching", 0), ("on", 100), ("on", 50), ("error", None)],
        ["found", "none", "null_mx", "error"],
    )
]


@pytest.mark.parametrize("settings", SETTINGS)
def test_email_signature_check_never_counts_against_a_lead(settings):
    with_signature = email_fix_fit(email(dkim="found", **settings))
    without_signature = email_fix_fit(email(dkim="not_confirmed", **settings))
    assert with_signature == without_signature
    assert "dkim" not in without_signature.reason.lower()
    assert "signature" not in without_signature.reason.lower()


@pytest.mark.parametrize("settings", SETTINGS)
def test_every_score_is_in_range_with_a_reason(settings):
    fit = email_fix_fit(email(**settings))
    assert fit.label == label_for(fit.score)
    assert fit.score is None or 0 <= fit.score <= 100
    assert fit.reason and fit.reason.endswith(".")


@pytest.mark.parametrize(
    "check, score, label",
    [
        (skipped_email_check("no_own_domain", "Their website and email are on shared addresses."), 0, "Not a fit"),
        (skipped_email_check("directory", "Only a directory page is listed."), None, "Unknown"),
        (skipped_email_check("no_website", "No website listed in the sheet."), None, "Unknown"),
        (EmailCheck(domain="gone.test", status="domain_not_found"), None, "Unknown"),
        (EmailCheck(domain="joes.test", status="lookup_failed"), None, "Unknown"),
    ],
)
def test_email_fix_when_nothing_could_be_checked(check, score, label):
    fit = email_fix_fit(check)
    assert (fit.score, fit.label) == (score, label)
    assert fit.reason


def test_domain_that_does_not_exist_says_so():
    fit = email_fix_fit(EmailCheck(domain="gone.test", status="domain_not_found"))
    assert fit.reason.startswith("gone.test doesn't exist")


# --------------------------------------------------------------------- Never Miss a Job


@pytest.mark.parametrize(
    "niche", ["Plumbing", "HVAC", "Heating & Air", "A/C Repair", "Electrician", "Locksmith", "Garage Door Repair",
              "Roofing", "Towing", "Water Damage Restoration", "Tree Service", "Pest Control", "Septic",
              "Drain Cleaning", "Appliance Repair"],
)
def test_urgent_trades(niche):
    assert is_urgent_trade(niche)


@pytest.mark.parametrize(
    "niche", ["Landscaping", "House Cleaning", "Painting", "Auto Repair", "Pool Service", "Moving", "Photography",
              "Street Paving", "Waterproofing", "Blockwork", "Lilac Florist", ""],
)
def test_other_trades(niche):
    assert not is_urgent_trade(niche)


@pytest.mark.parametrize(
    "status, why",
    [
        ("no_website", "No website listed"),
        ("directory", "Only a directory or social media page is listed"),
        ("directory_redirect", "Their website forwards to a social media or directory page"),
        ("robots_blocked", "Their website asks robots not to read it"),
        ("unreachable", "Their website couldn't be reached"),
        ("http_error", "Their website showed an error page"),
    ],
)
def test_never_miss_without_a_readable_website_goes_by_trade(status, why):
    urgent = never_miss_fit(business(niche="Plumbing"), site(status))
    other = never_miss_fit(business(niche="Landscaping"), site(status))
    assert (urgent.score, urgent.label) == (50, "Medium")
    assert (other.score, other.label) == (40, "Low")
    assert urgent.reason == "%s, so this is based on their trade only. Urgent-call trade (Plumbing)." % why
    assert other.reason == "%s, so this is based on their trade only." % why


@pytest.mark.parametrize(
    "niche, signals, score, label, says",
    [
        # Says 24/7 and emergencies, shows a phone, no booking or chat: the best fit.
        ("Plumbing", dict(after_hours="24/7 Emergency Plumbing", emergency="24/7 Emergency Plumbing"), 100, "High",
         ['Advertises after-hours and emergency service ("24/7 Emergency Plumbing").']),
        ("Plumbing", dict(after_hours="Open 24/7", emergency="Emergency repairs"), 100, "High",
         ['Advertises after-hours service ("Open 24/7").', 'Offers emergency service ("Emergency repairs").']),
        ("Landscaping", dict(), 65, "Medium",
         ["Shows a phone number for customers to call.",
          "No online booking or website chat, so a phone call is the main way in."]),
        ("Landscaping", dict(booking="Housecall Pro booking"), 45, "Medium",
         ["Already takes bookings online (Housecall Pro booking)."]),
        ("Landscaping", dict(booking="Housecall Pro booking", chat="Podium chat"), 30, "Low",
         ["Already has a website chat (Podium chat)."]),
        ("Landscaping", dict(phone=False), 35, "Low", ["No phone number on the website."]),
        ("Landscaping", dict(answering="Live answering service"), 40, "Low",
         ['Mentions live answering ("Live answering service").']),
        ("Landscaping", dict(phone=None, form=None, booking=None, chat=None, after_hours=None), 40, "Low",
         ["Couldn't tell from the website: phone number, contact form, online booking, chat, after-hours claims."]),
        # Never below 0.
        ("Landscaping", dict(phone=False, booking="Jobber booking", chat="Podium chat", answering="Call center"),
         0, "Not a fit", ["Mentions live answering"]),
    ],
)
def test_never_miss_fit(niche, signals, score, label, says):
    fit = never_miss_fit(business(niche=niche), site(**signals))
    assert (fit.score, fit.label) == (score, label)
    for words in says:
        assert words in fit.reason


# --------------------------------------------------------------------- the demo businesses

DEMO = [
    # name, website, niche, Email Fix, Never Miss a Job
    ("Acme Plumbing", "acmeplumbing.test", "Plumbing", (100, "High"), (100, "High")),
    ("Bayou Comfort Heating & Air", "www.bayoucomfort.test", "HVAC", (50, "Medium"), (40, "Low")),
    ("Closed Door Roofing", "closeddoorroofing.test", "Roofing", (0, "Not a fit"), (50, "Medium")),
    ("Picky Pest Control", "pickypest.test", "Pest Control", (100, "High"), (95, "High")),
    ("Gulf Coast Electric", "gulfcoastelectric.test", "Electrician", (50, "Medium"), (75, "High")),
    ("Ghost Garage Doors", "ghostgaragedoors.test", "Garage Doors", (None, "Unknown"), (50, "Medium")),
    ("Quiet Landscaping", "quietlandscaping.test", "Landscaping", (0, "Not a fit"), (35, "Low")),
    ("Shield Locksmith", "shieldlocksmith.test", "Locksmith", (100, "High"), (95, "High")),
    ("Brightside Painting", "brightsidepainting.test", "Painting", (70, "High"), (30, "Low")),
    ("Lone Pine Fencing", "movedfencing.test", "Fencing", (40, "Low"), (40, "Low")),
    ("Old School Auto Repair", "oldschoolauto.test", "Auto Repair", (95, "High"), (65, "Medium")),
    ("Splitkey Pools", "splitkeypools.test", "Pool Service", (35, "Low"), (45, "Medium")),
    ("Nullmail Handyman", "nullmailhandyman.test", "Handyman", (0, "Not a fit"), (65, "Medium")),
]


@pytest.mark.parametrize("name, website, niche, expected_email_fix, expected_never_miss", DEMO)
def test_demo_businesses(dns, fixtures_dir, clock, name, website, niche, expected_email_fix, expected_never_miss):
    client = FixtureHttpClient.from_manifest(fixtures_dir / "web" / "manifest.json")
    fetcher = PoliteFetcher(client, "S4D-LeadFinder/1.0 (+test)", min_delay=2.0, clock=clock.time, sleep=clock.sleep)
    lead = Business(2, name, website, niche, "Houston")
    found = check_website(lead, fetcher)
    domain = website.replace("www.", "")
    email_fix = email_fix_fit(check_email(domain, dns), found)
    never_miss = never_miss_fit(lead, found)
    assert (email_fix.score, email_fix.label) == expected_email_fix
    assert (never_miss.score, never_miss.label) == expected_never_miss
