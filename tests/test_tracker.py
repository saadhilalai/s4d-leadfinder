"""The extra columns of the Google Sheet tracker (leadfinder/tracker.py)."""

import pytest

from leadfinder import tracker
from leadfinder.models import (
    Business,
    DmarcResult,
    EmailCheck,
    Fit,
    Lead,
    Outreach,
    Signal,
    SpfResult,
    WebsiteCheck,
)


def fit(score, label="High", reason="a reason"):
    return Fit(score=score, label=label if score is not None else "Unknown", reason=reason)


def make_lead(first_name="", evidence="", domain="acmeplumbing.test", email_status="checked",
              first_line="Saw your website.", greeting="Hi Mike,", email_fix=None, never_miss=None):
    website = WebsiteCheck(status="ok", owner_first_name=first_name, owner_evidence=evidence)
    return Lead(
        business=Business(row_number=2, name="Acme Plumbing", website="https://" + domain),
        website=website,
        email=EmailCheck(domain=domain, status=email_status),
        email_fix=email_fix or fit(80, reason="No fake-email protection."),
        never_miss=never_miss or fit(30, "Low", "Online booking already."),
        outreach=Outreach(angle="email_fix", greeting=greeting, first_line=first_line,
                          first_line_email_fix=first_line, first_line_never_miss="", subject_line="A quick note"),
        checked_at="2026-12-08 10:00",
    )


# ------------------------------------------------------------- contact role


@pytest.mark.parametrize("evidence, role", [
    ("Mike is the owner of Acme Plumbing.", "Owner"),
    ("Owned and operated by Mike since 1998.", "Owner"),
    ("Meet Mike, co-owner.", "Owner"),
    ("Mike, proprietor.", "Owner"),
    ("Mike founded Acme Plumbing in 1998.", ""),   # founder, not said to be the owner
    ("Mike is our lead technician.", ""),
])
def test_contact_role_is_owner_only_when_the_site_says_so(evidence, role):
    assert tracker.contact_role(WebsiteCheck(status="ok", owner_first_name="Mike", owner_evidence=evidence)) == role


def test_no_name_means_no_role():
    assert tracker.contact_role(WebsiteCheck(status="ok", owner_evidence="The owner will call you back.")) == ""


# ---------------------------------------------------- what they do by hand


def site(**signals):
    website = WebsiteCheck(status="ok")
    for name, value in signals.items():
        setattr(website, name, value if isinstance(value, Signal) else Signal(value=value))
    return website


def test_by_hand_phone_and_form_only():
    website = site(online_booking=False, chat_widget=False, phone_shown=True, contact_form=True)
    assert tracker.by_hand_note(website) == "No online booking, no chat, phone and contact form only."


def test_by_hand_with_booking_and_claims():
    website = site(online_booking=True, chat_widget=False, phone_shown=True, answering_service=True,
                   after_hours=Signal(value=True, quote="Open 24/7 for emergencies"))
    assert tracker.by_hand_note(website) == (
        "Online booking, no chat, phone, mentions an answering service, advertises 24/7 service.")


def test_by_hand_no_phone_shown():
    website = site(online_booking=False, chat_widget=True, phone_shown=False, contact_form=True)
    assert tracker.by_hand_note(website) == "No online booking, website chat, contact form, no phone number shown."


def test_by_hand_leaves_out_what_the_site_did_not_show():
    assert tracker.by_hand_note(site(phone_shown=True)) == "Phone."
    assert tracker.by_hand_note(site()) == "Couldn't tell from the website."


def test_by_hand_is_blank_when_the_website_was_not_read():
    assert tracker.by_hand_note(WebsiteCheck(status="no_website")) == ""


# ------------------------------------------------------------ problems found


def checked(dmarc=None, spf=None):
    return EmailCheck(domain="acme.test", status="checked", dmarc=dmarc, spf=spf)


@pytest.mark.parametrize("dmarc, spf, words", [
    (DmarcResult("none"), SpfResult("broken", problem_kind="typo"), "No fake-email protection. Typo in SPF."),
    (DmarcResult("watching"), SpfResult("missing"), "Fake-email protection only watching. SPF missing."),
    (DmarcResult("on", pct=50), SpfResult("ok"), "Fake-email protection only partly on."),
    (DmarcResult("on", pct=100), SpfResult("ok"), "None found."),
    (DmarcResult("on"), SpfResult("broken", problem_kind="multiple"), "More than one SPF record."),
    (DmarcResult("on"), SpfResult("broken", problem_kind="too_many_lookups"), "SPF too long (over 10 lookups)."),
    (DmarcResult("on"), SpfResult("broken", problem_kind="syntax"), "SPF broken."),
    (DmarcResult("on"), SpfResult("ok", allows_anyone=True), "SPF approves everyone (+all)."),
    (DmarcResult("error"), SpfResult("error"), "Couldn't check fake-email protection. Couldn't check SPF."),
])
def test_problems_found_in_plain_words(dmarc, spf, words):
    assert tracker.problems_found(checked(dmarc, spf)) == words


def test_problems_found_when_the_check_could_not_run():
    assert tracker.problems_found(EmailCheck(domain="gone.test", status="domain_not_found")) == (
        "The website's domain doesn't exist.")
    assert tracker.problems_found(EmailCheck(domain="acme.test", status="lookup_failed")) == (
        "Couldn't check (the lookups failed).")
    assert tracker.problems_found(EmailCheck(status="skipped")) == ""


def test_problems_found_never_mentions_the_signature_or_spam():
    for kind in ("typo", "multiple", "too_many_lookups", "other"):
        words = tracker.problems_found(checked(DmarcResult("none"), SpfResult("broken", problem_kind=kind)))
        for banned in ("DKIM", "signature", "spam"):
            assert banned.lower() not in words.lower()


# ------------------------------------------------------- package and score


@pytest.mark.parametrize("email_fix, never_miss, package", [
    (80, 40, "Email Fix"),
    (40, 80, "Never Miss a Job"),
    (60, 60, "Email Fix"),        # tied
    (None, 30, "Never Miss a Job"),
    (30, None, "Email Fix"),
    (None, None, ""),
])
def test_recommended_package(email_fix, never_miss, package):
    assert tracker.recommended_package(fit(email_fix), fit(never_miss)) == package


@pytest.mark.parametrize("score, stars", [
    (100, "5"), (85, "5"), (84, "4"), (70, "4"), (69, "3"), (45, "3"),
    (44, "2"), (20, "2"), (19, "1"), (0, "1"),
])
def test_fit_score_1_to_5(score, stars):
    assert tracker.fit_score_1_to_5(fit(score), fit(None)) == stars
    assert tracker.fit_score_1_to_5(fit(0), fit(score)) == stars  # the higher of the two


def test_unknown_fit_score_is_blank():
    assert tracker.fit_score_1_to_5(fit(None), fit(None)) == ""


# -------------------------------------------------------------- proof link


def test_proof_link_with_a_real_first_name():
    lead = make_lead(first_name="Mike", evidence="Mike is the owner.")
    assert tracker.proof_link(lead) == "https://s4dcorp.com/?d=acmeplumbing.test&n=Mike"


def test_proof_link_without_a_name_has_no_n():
    assert tracker.proof_link(make_lead()) == "https://s4dcorp.com/?d=acmeplumbing.test"


def test_proof_link_names_are_made_safe_for_a_web_address():
    lead = make_lead(first_name="José", evidence="José is the owner.")
    assert tracker.proof_link(lead) == "https://s4dcorp.com/?d=acmeplumbing.test&n=Jos%C3%A9"


def test_no_proof_link_without_a_domain_of_their_own():
    assert tracker.proof_link(make_lead(domain="")) == ""
    assert tracker.proof_link(make_lead(email_status="domain_not_found")) == ""


# ------------------------------------------------------------ email and notes


def test_email_body_is_the_greeting_and_first_line():
    assert tracker.email_body(make_lead()) == "Hi Mike,\n\nSaw your website."
    assert tracker.email_body(make_lead(first_line="")) == ""


def test_notes_have_both_scores_and_where_the_name_came_from():
    lead = make_lead(first_name="Mike", evidence="Mike is the owner of Acme Plumbing.",
                     never_miss=fit(None, reason="Couldn't read the website."))
    assert tracker.tracker_notes(lead) == (
        "Email Fix: High (80) - No fake-email protection.\n"
        "Never Miss a Job: Unknown - Couldn't read the website.\n"
        "Owner name: Mike is the owner of Acme Plumbing.")


def test_notes_without_a_name():
    assert "Owner name" not in tracker.tracker_notes(make_lead())
