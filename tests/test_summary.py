"""The short summary at the end of a run."""

from helpers import business, email, make_lead, site
from leadfinder.emailcheck import skipped_email_check
from leadfinder.models import EmailCheck
from leadfinder.summary import count_leads, duration, format_summary, rows_to_look_at


def numbered(row, name, **kwargs):
    lead_business = business(name=name)
    lead_business.row_number = row
    return make_lead(lead_business=lead_business, **kwargs)


LEADS = [
    numbered(2, "Acme Plumbing", website=site(after_hours="24/7 service", owner="Mike", public_email="a@joes.test"),
             check=email(dmarc="none", spf="broken", kind="typo")),
    numbered(3, "Bayou Comfort", website=site(booking="Jobber booking", chat="Podium chat"),
             check=email(dmarc="watching", dkim="not_confirmed")),
    numbered(4, "Splitkey Pools", check=email(dmarc="on", pct=50, spf="broken", kind="multiple")),
    numbered(5, "Closed Door Roofing", website=site("robots_blocked"), check=email()),
    numbered(6, "Ghost Garage Doors", website=site("unreachable"),
             check=EmailCheck(domain="ghost.test", status="domain_not_found")),
    numbered(7, "Lone Star Lawn", website=site("directory"),
             check=skipped_email_check("directory", "Only a directory link.")),
    numbered(8, "Old School Auto", website=site("unreachable"), check=email(dmarc="none", spf="missing", anyone=False)),
    numbered(9, "Flaky DNS Co", check=EmailCheck(domain="flaky.test", status="lookup_failed")),
    numbered(10, "Plus All Paving", check=email(anyone=True, spf="ok", dmarc="error")),
]


def test_counts():
    counts = count_leads(LEADS)
    assert counts["businesses"] == 9
    assert counts["email_checked"] == 6
    assert (counts["dmarc_none"], counts["dmarc_watching"], counts["dmarc_partly"], counts["dmarc_on"],
            counts["dmarc_error"]) == (2, 1, 1, 1, 1)
    assert (counts["spf_missing"], counts["spf_broken"], counts["spf_anyone"]) == (1, 2, 1)
    assert (counts["spf_broken_typo"], counts["spf_broken_multiple"]) == (1, 1)
    assert counts["dkim_found"] == 5
    assert (counts["email_domain_not_found"], counts["email_lookup_failed"], counts["email_skipped_directory"]) == (1, 1, 1)
    assert counts["website_read"] == 5
    assert (counts["website_robots_blocked"], counts["website_unreachable"], counts["website_directory"]) == (1, 2, 1)
    assert (counts["after_hours"], counts["online_booking"], counts["chat_widget"]) == (1, 1, 1)
    assert (counts["public_email"], counts["owner_first_name"]) == (1, 1)
    assert sum(counts["email_fix_" + label] for label in ("High", "Medium", "Low", "Not a fit", "Unknown")) == 9


def test_summary_text():
    text = format_summary(LEADS, "my-data/tracker.csv", "my-data/tracker-leads-20261205-1403.csv", 65,
                          ["Skipped 1 row with no business name and no website (row 12)."])
    assert text.startswith("S4D Lead Finder - summary\n")
    assert "Checked 9 businesses in 1 min 5 s. No emails were sent." in text
    assert "Email settings (checked for 6 of 9)" in text
    assert "  No fake-email protection (DMARC)        2" in text
    assert "  Approved-senders list (SPF) broken      2   (typo 1, more than one list 1)" in text
    assert "  Approved-senders list (SPF) missing     1" in text
    assert "(not confirmed is not a problem)" in text
    assert "  Couldn't check: fake-email protection 1 (try again later)" in text
    assert "  Not checked: directory or social link only 1, domain doesn't exist 1, lookups failed 1" in text
    assert "Websites (read for 5 of 9)" in text
    assert "  Not read: directory or social media link 1, robots.txt said no 1, couldn't reach 2" in text
    assert "Best Email Fix leads:        Acme Plumbing (100), Old School Auto (100)\n" in text
    assert "Row 6, Ghost Garage Doors: the website's domain doesn't exist - check the address in your sheet." in text
    assert "Row 8, Old School Auto: couldn't read the website." in text
    assert "Row 9, Flaky DNS Co: the email lookups failed - try again later." in text
    assert "Row 10, Plus All Paving: some email lookups failed - try again later." in text
    assert text.endswith("Notes\n  Skipped 1 row with no business name and no website (row 12).\n")


def test_fit_table_lines_up():
    text = format_summary(LEADS)
    header = next(line for line in text.splitlines() if line.startswith("Fit "))
    rows = [line for line in text.splitlines() if line.startswith(("  Email Fix ", "  Never Miss a Job"))]
    for row in rows:
        for label in ("High", "Medium", "Low", "Not a fit", "Unknown"):
            end = header.index(label) + len(label)
            assert row[end - 1].isdigit() and (len(row) == end or row[end] == " ")


def test_one_business_and_nothing_rated_high():
    text = format_summary([make_lead()])
    assert "Checked 1 business. No emails were sent." in text
    assert "Best Email Fix leads:        none rated High" in text
    assert "Rows to look at" not in text


def test_many_high_leads_and_many_rows_to_look_at():
    high = [numbered(i, "Lead %d" % i, check=email(dmarc="none", spf="missing")) for i in range(2, 10)]
    assert "Lead 2 (100), Lead 3 (100), Lead 4 (100), Lead 5 (100), Lead 6 (100), and 3 more" in format_summary(high)
    failing = [numbered(i, "Fail %d" % i, check=EmailCheck(domain="x.test", status="lookup_failed")) for i in range(2, 15)]
    text = format_summary(failing)
    assert "  ...and 3 more (see the Notes column)." in text
    assert len(rows_to_look_at(failing)) == 13


def test_stopped_early():
    assert "The run was stopped early" in format_summary([make_lead()], stopped_early=True)


def test_duration():
    assert [duration(s) for s in (4.4, 59.6, 65, 3600, 3725)] == ["4 s", "1 min 0 s", "1 min 5 s", "1 h 0 min", "1 h 2 min"]
