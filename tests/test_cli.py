"""The command line, run from start to finish on the demo list (saved pages and DNS answers)."""

import csv
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from leadfinder import cli
from leadfinder.config import REPO_DIR, Settings, load_settings
from leadfinder.dns_client import CachingResolver
from leadfinder.domains import host_of, normalize_website, registrable_domain
from leadfinder.html_page import parse_page
from leadfinder.http_client import UrllibHttpClient

SAMPLE = REPO_DIR / "examples" / "sample-businesses.csv"
WEB = REPO_DIR / "tests" / "fixtures" / "web"


def read_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


TRACKER_TITLES = [
    "Lead ID", "Business name", "Niche", "City", "Website", "Contact name", "Contact role", "Email", "Phone",
    "Where we found them", "Approx. team size", "What they do by hand now", "Problems we found",
    "Recommended package", "Sample or proof link", "Email subject", "Email body", "Fit score (1-5)", "Vetted by",
    "Vetted date", "Status", "Date sent", "Follow-up 1 date", "Follow-up 2 date", "Reply date", "Reply summary",
    "Next step", "Setup value $", "Monthly value $", "Notes", "Follow-up 1 (day 3)", "Follow-up 2 (day 7)",
]
ALWAYS_BLANK = ["Lead ID", "Approx. team size", "Vetted by", "Vetted date", "Date sent", "Follow-up 1 date",
                "Follow-up 2 date", "Reply date", "Reply summary", "Next step", "Setup value $", "Monthly value $",
                "Follow-up 1 (day 3)", "Follow-up 2 (day 7)"]


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    """One demo run shared by the tests below."""
    folder = tmp_path_factory.mktemp("demo")
    out = folder / "leads.csv"
    capture = folder / "printed.txt"
    real_stdout = sys.stdout
    with open(capture, "w", encoding="utf-8") as sys.stdout:
        code = cli.main(["--demo", "-o", str(out)])
    sys.stdout = real_stdout
    with open(out, encoding="utf-8-sig", newline="") as handle:
        titles = next(csv.reader(handle))
    return {
        "code": code,
        "titles": titles,
        "tracker": read_rows(out),
        "details": read_rows(folder / "leads-details.csv"),
        "summary": (folder / "leads-summary.txt").read_text(encoding="utf-8"),
        "printed": capture.read_text(encoding="utf-8"),
    }


def by_name(rows, column="Business Name"):
    return {row[column]: row for row in rows}


def test_demo_runs_from_start_to_finish(demo):
    assert demo["code"] == 0
    assert len(demo["tracker"]) == len(demo["details"]) == 16
    assert "Nothing is fetched from the internet." in demo["printed"]
    assert "[16/16]" in demo["printed"] and "Saved the results for your tracker to" in demo["printed"]
    assert "Saved the full details to" in demo["printed"]
    assert "Checked 16 businesses" in demo["summary"] and "No emails were sent." in demo["summary"]
    # Nothing went wrong anywhere (a network attempt would show up here).
    assert not any("Something went wrong" in row["Notes"] for row in demo["details"])


def test_tracker_csv_has_exactly_your_tracker_columns(demo):
    assert demo["titles"] == TRACKER_TITLES
    assert [title for title, _ in load_settings(REPO_DIR / "leadfinder.toml").columns] == TRACKER_TITLES
    for row in demo["tracker"]:
        assert all(row[title] == "" for title in ALWAYS_BLANK)
        assert row["Status"] == "New"
        assert row["Recommended package"] in ("Email Fix", "Never Miss a Job")
        assert row["Fit score (1-5)"] in ("1", "2", "3", "4", "5")


def test_full_details_keep_everything_and_your_other_columns(demo):
    details = demo["details"]
    settings_titles = [title for title, _ in load_settings(REPO_DIR / "leadfinder.toml").details_columns]
    assert list(details[0].keys()) == settings_titles + ["Status", "Notes (from your CSV)"]
    assert details[0]["Status"] == "New" and details[0]["Notes (from your CSV)"] == "Sample row (made up)"
    # Both files have the same businesses in the same order.
    assert [row["Business Name"] for row in details] == [row["Business name"] for row in demo["tracker"]]


def test_tracker_rows(demo):
    rows = by_name(demo["tracker"], "Business name")
    acme = rows["Acme Plumbing"]
    assert acme["Contact name"] == "Mike" and acme["Contact role"] == "Owner"
    assert acme["Email"] == "info@acmeplumbing.test"
    assert acme["Where we found them"] == "https://acmeplumbing.test/contact/"
    assert acme["Phone"] == "(713) 555-0101"
    assert acme["What they do by hand now"] == (
        "No online booking, no chat, phone and contact form only, advertises 24/7 service.")
    assert acme["Problems we found"] == "No fake-email protection. Typo in SPF."
    assert acme["Recommended package"] == "Email Fix" and acme["Fit score (1-5)"] == "5"
    assert acme["Sample or proof link"] == "https://s4dcorp.com/?d=acmeplumbing.test&n=Mike"
    assert acme["Email subject"] == "Quick question about your acmeplumbing.test email"
    assert acme["Email body"].startswith("Hi Mike,\n\nRight now anyone can send an email that looks like it came")
    notes = acme["Notes"].split("\n")
    assert notes[0].startswith("Email Fix: High (100) - No fake-email protection (DMARC)")
    assert notes[1].startswith("Never Miss a Job: High (100) - Advertises after-hours and emergency service")
    assert notes[2] == ('Owner name: The about page says: "Hi, I\'m Mike Alvarez, owner of Acme Plumbing. '
                        'I\'ve been fixing Houston pipes since 2004."')
    # No owner's name: no &n= at all, and "Hi there,".
    gulf = rows["Gulf Coast Electric"]
    assert gulf["Sample or proof link"] == "https://s4dcorp.com/?d=gulfcoastelectric.test"
    assert gulf["Recommended package"] == "Never Miss a Job" and gulf["Fit score (1-5)"] == "4"
    assert gulf["Email body"].startswith("Hi there,\n\nI saw that Gulf Coast Electric offers 24-hour service.")
    # Named as the founder, not the owner: a contact name but no role.
    split = rows["Splitkey Pools"]
    assert (split["Contact name"], split["Contact role"]) == ("Kevin", "")
    # No domain of their own (Wix site, Gmail address): no proof link.
    sparkle = rows["Sparkle Clean Houston"]
    assert sparkle["Sample or proof link"] == "" and sparkle["Problems we found"] == ""
    # The domain doesn't exist: no proof link either.
    assert rows["Ghost Garage Doors"]["Sample or proof link"] == ""
    assert rows["Closed Door Roofing"]["Problems we found"] == "None found."


def test_demo_details(demo):
    rows = by_name(demo["details"])
    acme = rows["Acme Plumbing"]
    assert (acme["Email Fix Fit"], acme["Email Fix Score"], acme["Never Miss Fit"]) == ("High", "100", "High")
    assert (acme["Owner First Name"], acme["Public Email"], acme["Greeting"]) == (
        "Mike", "info@acmeplumbing.test", "Hi Mike,")
    assert acme["First Line"].startswith("Right now anyone can send an email that looks like it came from")
    yelp_only = rows["Lone Star Lawn"]
    assert yelp_only["Email Fix Fit"] == "Unknown" and yelp_only["Public Email"] == ""
    no_site = rows["Bluebonnet Movers"]
    assert no_site["Website Status"] and no_site["Greeting"] == "Hi there,"
    assert rows["Closed Door Roofing"]["Website Status"] == "The site asks robots not to read it (respected)"


def fixture_text_for(website_cell):
    """Everything this business's saved demo pages show a visitor.

    Addresses hidden from robots by Cloudflare's email protection count
    as shown: every visitor sees them on the page.
    """
    domain = registrable_domain(host_of(normalize_website(website_cell)))
    manifest = json.loads((WEB / "manifest.json").read_text(encoding="utf-8"))
    text = ""
    for url, route in manifest.items():
        if url.startswith("//") or registrable_domain(host_of(url)) != domain:
            continue
        html = (WEB / route["file"]).read_text(encoding="utf-8") if "file" in route else route.get("body", "")
        text += html + " " + " ".join(parse_page(html, url).protected_emails)
    # "kevin [at] splitkeypools [dot] test" is how some sites write their address for visitors.
    text = re.sub(r"\s*[\[(]\s*at\s*[\])]\s*", "@", text, flags=re.I)
    text = re.sub(r"\s*[\[(]\s*dot\s*[\])]\s*", ".", text, flags=re.I)
    return text.lower()


def test_emails_and_owner_names_are_only_ever_copied_from_their_own_site(demo):
    rows = demo["details"]
    found = 0
    for row in rows:
        shown = fixture_text_for(row["Website"]) if row["Website"] else ""
        addresses = [row["Public Email"]] + [a for a in row["Other Emails"].split(", ") if a]
        for address in filter(None, addresses):
            assert address.lower() in shown, "%s: %s is not on their site" % (row["Business Name"], address)
            found += 1
        if row["Owner First Name"]:
            assert row["Owner First Name"].lower() in shown
    assert found >= 8  # the check above really ran


def test_opening_lines_follow_the_rules(demo):
    for row in demo["details"]:
        lines = [row[title] for title in ("First Line", "Email Fix Line", "Never Miss Line", "Subject Line",
                                          "Email Body")]
        text = " ".join(lines).lower()
        assert "dkim" not in text and "signature" not in text
        assert "spam" not in row["Subject Line"].lower()
        if "spam" in text:
            assert row["Approved Senders (SPF)"] in ("Missing", "Broken")
        assert "!" not in text
        assert row["First Line"] or row["Website Status"] != "Read" or row["Greeting"]


def test_limit_and_from_row(tmp_path, capsys):
    out = tmp_path / "part.csv"
    assert cli.main(["--demo", "--from-row", "5", "--limit", "2", "-o", str(out)]) == 0
    assert [row["Business name"] for row in read_rows(out)] == ["Closed Door Roofing", "Picky Pest Control"]
    printed = capsys.readouterr().out
    assert "Checking 2 businesses: rows 5 to 6." in printed
    summary = (tmp_path / "part-summary.txt").read_text(encoding="utf-8")
    assert ("--limit 2 was used, so rows from 7 on were not checked. To carry on from there, run the same "
            "command again with --from-row 7 (and leave out --limit to check all the rest).") in summary


def test_ctrl_c_keeps_the_finished_rows(tmp_path, monkeypatch, capsys):
    def stopped_after_one(businesses, checker, workers, on_finished=None):
        lead = checker.check(businesses[0])
        on_finished(0, lead)
        yield lead
        raise KeyboardInterrupt  # Ctrl+C

    monkeypatch.setattr(cli, "check_all", stopped_after_one)
    out = tmp_path / "out.csv"
    assert cli.main(["--demo", "-o", str(out)]) == 130
    assert [row["Business name"] for row in read_rows(out)] == ["Acme Plumbing"]
    assert [row["Business Name"] for row in read_rows(tmp_path / "out-details.csv")] == ["Acme Plumbing"]
    summary = (tmp_path / "out-summary.txt").read_text(encoding="utf-8")
    assert "The run was stopped early" in summary
    assert "rows from 3 on were not checked" in summary and "--from-row 3." in summary
    assert "Stopped. Saving the rows finished so far..." in capsys.readouterr().out


@pytest.mark.parametrize(
    "args, says",
    [
        (["nowhere.csv"], "Can't find the file nowhere.csv"),
        (["--demo", "--limit", "0"], "--limit needs a number of 1 or more."),
        (["--demo", "--from-row", "1"], "--from-row needs a row number of 2 or more"),
        (["--demo", "--from-row", "99"], "There are no businesses from row 99 on: the last one is on row 17."),
        (["--demo", "--config", "missing.toml"], "Can't find the settings file missing.toml."),
        (["--demo", "-o", "no-such-folder/out.csv"], "The folder no-such-folder doesn't exist."),
    ],
)
def test_problems_are_explained(tmp_path, monkeypatch, capsys, args, says):
    monkeypatch.chdir(tmp_path)
    assert cli.main(args) == 2
    error = capsys.readouterr().err
    assert error.startswith("Problem: ") and says in error


def test_a_mistake_in_the_settings_file_is_explained(tmp_path, capsys):
    settings = tmp_path / "leadfinder.toml"
    settings.write_text('[columns]\n"Business Name" = "name"\n"Score" = "email_fix_scor"\n', encoding="utf-8")
    assert cli.main(["--demo", "--config", str(settings), "-o", str(tmp_path / "out.csv")]) == 2
    error = capsys.readouterr().err
    assert 'asks for "email_fix_scor"' in error and "email_fix_score" in error


def test_your_input_file_is_never_overwritten(tmp_path, capsys):
    mine = tmp_path / "tracker.csv"
    shutil.copy(SAMPLE, mine)
    before = mine.read_bytes()
    assert cli.main([str(mine), "-o", str(mine)]) == 2
    assert "would overwrite your input file" in capsys.readouterr().err
    assert mine.read_bytes() == before


def test_settings_copy_a_column_this_csv_lacks(tmp_path):
    settings = tmp_path / "leadfinder.toml"
    settings.write_text('[columns]\n"Business Name" = "name"\n"Owner" = "input: Owner"\n', encoding="utf-8")
    out = tmp_path / "out.csv"
    assert cli.main(["--demo", "--limit", "1", "--config", str(settings), "-o", str(out)]) == 0
    assert read_rows(out)[0]["Owner"] == ""
    assert list(read_rows(out)[0]) == ["Business Name", "Owner"]  # no extra columns in the tracker file
    summary = (tmp_path / "out-summary.txt").read_text(encoding="utf-8")
    assert 'Your settings copy the column "Owner", but this CSV has no such column, so it is blank.' in summary


def test_no_csv_given_shows_the_help(capsys):
    assert cli.main([]) == 2
    assert "usage: leadfinder" in capsys.readouterr().out


def test_list_fields(capsys):
    assert cli.main(["--list-fields"]) == 0
    printed = capsys.readouterr().out
    assert "`email_fix_score`" in printed and "`first_line`" in printed


def test_version(capsys):
    with pytest.raises(SystemExit) as stop:
        cli.main(["--version"])
    assert stop.value.code == 0
    assert capsys.readouterr().out.strip() == "S4D Lead Finder 1.0.0"


# ------------------------------------------------------------ where results go


def test_results_go_next_to_your_csv_with_the_date_and_time(tmp_path):
    mine = tmp_path / "tracker.csv"
    paths = cli.output_paths(mine, None, "20261205-1403")
    assert [path.name for path in paths] == [
        "tracker-leads-20261205-1403.csv", "tracker-details-20261205-1403.csv", "tracker-summary-20261205-1403.txt"]
    assert all(path.parent == tmp_path for path in paths)
    # A second run in the same minute doesn't replace the first one's results.
    for path in paths:
        path.write_text("x")
    again = cli.output_paths(mine, None, "20261205-1403")
    assert [path.name for path in again] == [
        "tracker-leads-20261205-1403-2.csv", "tracker-details-20261205-1403-2.csv",
        "tracker-summary-20261205-1403-2.txt"]


def test_results_name_you_choose(tmp_path):
    paths = cli.output_paths(Path("tracker.csv"), str(tmp_path / "december"), "20261205-1403")
    assert [path.name for path in paths] == ["december.csv", "december-details.csv", "december-summary.txt"]
    folder = tmp_path / "results"
    folder.mkdir()
    csv_path, details_path, _ = cli.output_paths(Path("tracker.csv"), str(folder), "20261205-1403")
    assert csv_path == folder / "tracker-leads-20261205-1403.csv"
    assert details_path == folder / "tracker-details-20261205-1403.csv"


# ------------------------------------------------------------ the real tools (built, not used)


def test_real_runs_use_the_polite_settings():
    fetcher, resolver = cli.build_tools(Settings(contact="https://s4d.example", seconds_between_pages=3.0), demo=False)
    client = fetcher._client
    assert isinstance(client, UrllibHttpClient) and isinstance(resolver, CachingResolver)
    assert client.user_agent.startswith("S4D-LeadFinder/1.0.0 (") and "contact: https://s4d.example" in client.user_agent
    assert fetcher.limiter.min_interval == 3.0
    assert client.timeout == 15.0


# ------------------------------------------------------------ run as a program


def run_program(tmp_path, *args, close_stdout=False, unbuffered=False):
    env = dict(os.environ, PYTHONPATH=str(REPO_DIR))
    env.pop("PYTHONUNBUFFERED", None)
    if unbuffered:
        env["PYTHONUNBUFFERED"] = "1"
    process = subprocess.Popen([sys.executable, "-m", "leadfinder", *args], cwd=str(tmp_path), env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if close_stdout:
        process.stdout.close()  # like "| head": nobody reads the messages any more
        code = process.wait(timeout=120)
        return code, "", process.stderr.read().decode("utf-8", "replace")
    out, err = process.communicate(timeout=120)
    return process.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def test_program_runs(tmp_path):
    code, out, err = run_program(tmp_path, "--demo", "--limit", "2", "-o", "out.csv")
    assert (code, err) == (0, "")
    assert "[2/2]" in out and len(read_rows(tmp_path / "out.csv")) == 2


@pytest.mark.parametrize("unbuffered", [False, True])
def test_cut_off_messages_do_not_stop_the_run(tmp_path, unbuffered):
    code, _, err = run_program(tmp_path, "--demo", "-o", "out.csv", close_stdout=True, unbuffered=unbuffered)
    assert (code, err) == (0, "")
    assert len(read_rows(tmp_path / "out.csv")) == 16
    assert "No emails were sent." in (tmp_path / "out-summary.txt").read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize("script", ["leadfinder.sh", "run-tests.sh"])
def test_start_scripts_are_valid(script):
    path = REPO_DIR / script
    assert os.access(path, os.X_OK), "%s must be executable" % script
    assert subprocess.run(["bash", "-n", str(path)]).returncode == 0


def test_every_command_in_the_guides_is_valid():
    found = 0
    for guide in ("RUN.md", "README.md", "my-data/README.md"):
        text = (REPO_DIR / guide).read_text(encoding="utf-8")
        for match in re.finditer(r"\./leadfinder\.sh((?: [^\s`#]+)*)", text):
            args = match.group(1).split()
            if "--help" in args:
                continue
            cli.build_parser().parse_args(args)  # an unknown option would stop here
            found += 1
    assert found >= 10
