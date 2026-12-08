"""Writing the results CSV."""

import csv

import pytest

from helpers import business, email, make_lead, site
from leadfinder.config import REPO_DIR
from leadfinder.emailcheck import skipped_email_check
from leadfinder.models import EmailCheck, Signal
from leadfinder.output import (
    FIELDS,
    LeadCsvWriter,
    field_value,
    fields_markdown,
    normalize_field_name,
    plan_columns,
    safe_cell,
)

LEADS = [
    make_lead(),
    make_lead(website=site(after_hours="24/7 Emergency Plumbing", booking="Jobber booking", owner="Mike",
                           public_email="mike@joes.test"),
              check=email(dmarc="none", spf="broken", kind="typo")),
    make_lead(website=site("no_website"), check=skipped_email_check("no_website", "No website listed.")),
    make_lead(website=site("robots_blocked"), check=EmailCheck(domain="gone.test", status="domain_not_found")),
    make_lead(website=site(phone=None, form=None, booking=None, chat=None, after_hours=None),
              check=email(dmarc="watching", pct=0, mx="null_mx", dkim="not_confirmed")),
]


@pytest.mark.parametrize("name", sorted(FIELDS))
def test_every_field_gives_text_for_every_kind_of_lead(name):
    for lead in LEADS:
        assert isinstance(field_value(name, lead), str)


def values(lead, *names):
    return [field_value(name, lead) for name in names]


def test_website_findings_in_plain_words():
    read = LEADS[1]
    assert values(read, "phone_shown", "online_booking", "online_booking_detail", "chat_widget", "after_hours",
                  "after_hours_quote", "website_status") == [
        "Yes", "Yes", "Jobber booking on the homepage", "No", "Yes", "24/7 Emergency Plumbing", "Read"]
    javascript_only = LEADS[4]
    assert values(javascript_only, "phone_shown", "contact_form", "chat_widget_detail") == ["Unknown", "Unknown", ""]
    # A website that wasn't read gives blanks, and the status says why.
    not_read = LEADS[3]
    assert values(not_read, "phone_shown", "after_hours", "website_status") == [
        "", "", "The site asks robots not to read it (respected)"]


def test_email_findings_in_plain_words():
    assert values(LEADS[0], "fake_email_protection", "spf", "spf_problem", "dkim", "email_provider", "email_check") == [
        "On (reject)", "OK", "", "Found (google)", "Google Workspace", "Checked"]
    assert values(LEADS[1], "fake_email_protection", "spf", "spf_problem") == [
        "None", "Broken", "'inlcude:_spf.google.com' is not valid (probably a typo of 'include')."]
    assert values(LEADS[4], "fake_email_protection", "dkim", "email_provider") == [
        "Watching only", "Not confirmed", "Takes no email"]
    assert values(LEADS[2], "email_check", "spf", "dkim") == ["Not checked", "", ""]
    assert values(LEADS[3], "email_check", "email_domain") == ["Domain doesn't exist", "gone.test"]


def test_partly_on_and_plus_all():
    partly = make_lead(check=email(dmarc="on", pct=50))
    assert field_value("fake_email_protection", partly) == "Partly on (reject, 50%)"
    anyone = make_lead(check=email(anyone=True))
    assert field_value("spf", anyone) == "OK, but approves everyone (+all)"
    assert "+all" in field_value("spf_problem", anyone)
    pct_zero = make_lead(check=email(dmarc="watching", pct=0))
    pct_zero.email.dmarc.policy = "quarantine"
    assert field_value("fake_email_protection", pct_zero) == "Watching only (quarantine at pct=0)"


def test_fit_and_outreach_fields():
    lead = LEADS[1]
    assert values(lead, "email_fix_fit", "email_fix_score", "lead_with", "greeting") == [
        "High", "100", "Email Fix", "Hi Mike,"]
    assert field_value("first_line", lead).startswith("Right now anyone can send an email")
    unknown = LEADS[2]
    assert values(unknown, "email_fix_fit", "email_fix_score") == ["Unknown", ""]


def test_notes_are_joined_without_repeats():
    lead = make_lead(website=site(), notes=["Same website as row 3."])
    lead.website.notes = ["Contact page not read.", "Same website as row 3."]
    lead.email.notes = ["Couldn't check the approved senders list for joes.test."]
    assert field_value("notes", lead) == (
        "Same website as row 3. | Contact page not read. | Couldn't check the approved senders list for joes.test.")


@pytest.mark.parametrize(
    "text, safe",
    [
        ("=HYPERLINK(\"http://evil.test\")", "'=HYPERLINK(\"http://evil.test\")"),
        ("+1 713 555 0101", "'+1 713 555 0101"),
        ("-5", "'-5"),
        ("@SUM(A1)", "'@SUM(A1)"),
        ("\t=1", "'\t=1"),
        ("Plain text", "Plain text"),
        ("", ""),
    ],
)
def test_text_from_websites_cannot_become_a_formula(text, safe):
    assert safe_cell(text) == safe


def test_website_text_is_guarded_but_your_own_columns_are_not():
    lead = make_lead(lead_business=business(name="+1 Plumbing"),
                     website=site(after_hours="=IMPORTXML(\"x\") 24/7"))
    assert field_value("after_hours_quote", lead) == "'=IMPORTXML(\"x\") 24/7"
    assert field_value("name", lead) == "+1 Plumbing"


def test_normalize_field_name():
    assert normalize_field_name(" Email Fix Score ") == "email_fix_score"
    assert normalize_field_name("email-fix-score") == "email_fix_score"
    assert normalize_field_name("INPUT:  Status ") == "input: Status"


def test_columns_follow_the_settings_and_copy_your_other_columns():
    lead = make_lead(lead_business=business())
    lead.business.original = {"Business Name": "Joe's Plumbing", "Website": "joes.test", "Status": "New",
                              "Notes": "Met at expo", "Rep": "Ana"}
    plan = plan_columns(
        [("Company", "name"), ("Rep", "input: Rep"), ("Notes", "notes"), ("Fit", "Email Fix Fit")],
        input_headers=["Business Name", "Website", "Status", "Notes", "Rep"],
        keep_other_input_columns=True,
        already_used=["Business Name", "Website"],
    )
    assert plan.titles == ["Company", "Rep", "Notes", "Fit", "Status", "Notes (from your CSV)"]
    assert plan.row(lead) == ["Joe's Plumbing", "Ana", "", "Not a fit", "New", "Met at expo"]
    only_listed = plan_columns([("Company", "name")], ["Business Name", "Status"], keep_other_input_columns=False)
    assert only_listed.titles == ["Company"]
    with pytest.raises(KeyError):
        plan_columns([("Oops", "not_a_field")])


def test_input_column_missing_from_this_csv_is_blank():
    plan = plan_columns([("Status", "input: Status")])
    assert plan.row(make_lead()) == [""]


def test_blank_and_fixed_text_columns():
    plan = plan_columns([("Lead ID", ""), ("Status", "text: New"), ("Formula", "text: =1+1")])
    assert plan.titles == ["Lead ID", "Status", "Formula"]
    assert plan.row(make_lead()) == ["", "New", "'=1+1"]  # text that could run as a formula is made safe


def test_csv_file_is_written_row_by_row_with_a_byte_order_mark(tmp_path):
    path = tmp_path / "leads.csv"
    plan = plan_columns([("Business Name", "name"), ("First Line", "first_line"), ("Score", "email_fix_score")])
    with LeadCsvWriter(path, plan) as writer:
        writer.write(LEADS[1])
        # Already on disk before the run ends.
        assert path.read_bytes().startswith(b"\xef\xbb\xbfBusiness Name,First Line,Score\r\n")
        assert len(list(csv.reader(path.open(encoding="utf-8-sig")))) == 2
        writer.write(LEADS[0])
    rows = list(csv.reader(path.open(encoding="utf-8-sig", newline="")))
    assert rows[0] == ["Business Name", "First Line", "Score"]
    assert rows[1][0] == "Joe's Plumbing" and rows[1][2] == "100"
    assert len(rows) == 3
    assert writer.rows == 2


def test_fields_document_is_up_to_date():
    # If this fails, run:  python -c "from leadfinder.output import fields_markdown; open('FIELDS.md','w').write(fields_markdown())"
    assert (REPO_DIR / "FIELDS.md").read_text(encoding="utf-8") == fields_markdown()


def test_signal_helpers_ignore_details_of_things_not_found():
    lead = make_lead(website=site())
    lead.website.online_booking = Signal(False, "no online booking on the homepage")
    assert field_value("online_booking_detail", lead) == ""
