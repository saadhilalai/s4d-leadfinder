"""Writing the results CSV.

Every column of the results is one "field" below. The settings file
(leadfinder.toml) chooses which fields become columns, in which order and
under which titles; it can also copy columns of the input CSV straight
through ("input: Status").

Text that comes from websites or DNS is written so that spreadsheet apps
can't mistake it for a formula. Columns copied from the input CSV are
written exactly as they were.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple, Union

from . import tracker
from .models import Lead, Signal

INPUT_PREFIX = "input:"
TEXT_PREFIX = "text:"
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


@dataclass(frozen=True)
class Field:
    name: str
    group: str
    description: str
    get: Callable[[Lead], object]
    from_input: bool = False  # copied from the input CSV: written exactly as it is


FIELDS: Dict[str, Field] = {}


def _field(name: str, group: str, description: str, from_input: bool = False):
    def register(get: Callable[[Lead], object]) -> Callable[[Lead], object]:
        FIELDS[name] = Field(name, group, description, get, from_input)
        return get

    return register


def _yes_no(lead: Lead, signal: Signal) -> str:
    """Yes / No / Unknown, or blank when the website wasn't read at all."""
    if not lead.website.loaded:
        return ""
    if signal.value is None:
        return "Unknown"
    return "Yes" if signal.value else "No"


def _found_detail(lead: Lead, signal: Signal) -> str:
    return signal.detail if lead.website.loaded and signal.value else ""


def _quote(lead: Lead, signal: Signal) -> str:
    return signal.quote if lead.website.loaded and signal.value else ""


def _checked(lead: Lead) -> bool:
    return lead.email.status == "checked"


# --------------------------------------------------------------------------
# From the input CSV
# --------------------------------------------------------------------------

INPUT = "From your CSV"


@_field("row", INPUT, "Row number in your CSV (the header is row 1).", from_input=True)
def _row(lead: Lead) -> object:
    return lead.business.row_number


@_field("name", INPUT, "Business name, as in your CSV.", from_input=True)
def _name(lead: Lead) -> object:
    return lead.business.name


@_field("website", INPUT, "Website, as in your CSV.", from_input=True)
def _website(lead: Lead) -> object:
    return lead.business.website


@_field("niche", INPUT, "Niche, as in your CSV.", from_input=True)
def _niche(lead: Lead) -> object:
    return lead.business.niche


@_field("city", INPUT, "City, as in your CSV.", from_input=True)
def _city(lead: Lead) -> object:
    return lead.business.city


# --------------------------------------------------------------------------
# Fit and opening lines
# --------------------------------------------------------------------------

FIT = "Fit and opening lines"


@_field("email_fix_fit", FIT, "Email Fix fit: High, Medium, Low, Not a fit or Unknown.")
def _email_fix_fit(lead: Lead) -> object:
    return lead.email_fix.label


@_field("email_fix_score", FIT, "Email Fix score from 0 to 100 (blank when Unknown).")
def _email_fix_score(lead: Lead) -> object:
    return lead.email_fix.score


@_field("email_fix_reason", FIT, "Why, in plain words.")
def _email_fix_reason(lead: Lead) -> object:
    return lead.email_fix.reason


@_field("never_miss_fit", FIT, "Never Miss a Job fit: High, Medium, Low, Not a fit or Unknown.")
def _never_miss_fit(lead: Lead) -> object:
    return lead.never_miss.label


@_field("never_miss_score", FIT, "Never Miss a Job score from 0 to 100 (blank when Unknown).")
def _never_miss_score(lead: Lead) -> object:
    return lead.never_miss.score


@_field("never_miss_reason", FIT, "Why, in plain words.")
def _never_miss_reason(lead: Lead) -> object:
    return lead.never_miss.reason


ANGLE_NAMES = {"email_fix": "Email Fix", "never_miss": "Never Miss a Job", "general": ""}


@_field("lead_with", FIT, "The offer the first line is about: Email Fix, Never Miss a Job, or blank for a general line.")
def _lead_with(lead: Lead) -> object:
    return ANGLE_NAMES.get(lead.outreach.angle, "")


@_field("greeting", FIT, '"Hi Mike," when their own website names the owner, otherwise "Hi there,".')
def _greeting(lead: Lead) -> object:
    return lead.outreach.greeting


@_field("first_line", FIT, "The personal first line, for the offer in lead_with.")
def _first_line(lead: Lead) -> object:
    return lead.outreach.first_line


@_field("subject_line", FIT, 'A subject line (it never says "spam").')
def _subject_line(lead: Lead) -> object:
    return lead.outreach.subject_line


@_field("email_fix_line", FIT, "A first line about the Email Fix (blank when there is nothing to fix).")
def _email_fix_line(lead: Lead) -> object:
    return lead.outreach.first_line_email_fix


@_field("never_miss_line", FIT, "A first line about Never Miss a Job (blank when it isn't a fit).")
def _never_miss_line(lead: Lead) -> object:
    return lead.outreach.first_line_never_miss


# --------------------------------------------------------------------------
# Contact details from their website
# --------------------------------------------------------------------------

CONTACT = "Contact details from their own website"


@_field("owner_first_name", CONTACT, "The owner's first name, only when their own website clearly says it.")
def _owner_first_name(lead: Lead) -> object:
    return lead.website.owner_first_name


@_field("owner_source", CONTACT, "Where their website names the owner, in its own words.")
def _owner_source(lead: Lead) -> object:
    return lead.website.owner_evidence


@_field("public_email", CONTACT, "An email address published on their website (never guessed or made up).")
def _public_email(lead: Lead) -> object:
    return lead.website.public_email


@_field("other_emails", CONTACT, "Other addresses published on their website.")
def _other_emails(lead: Lead) -> object:
    return lead.website.other_emails


@_field("phone", CONTACT, "The phone number shown on their website.")
def _phone(lead: Lead) -> object:
    return lead.website.phone


# --------------------------------------------------------------------------
# Website
# --------------------------------------------------------------------------

WEBSITE = "Website (homepage, contact page and, when needed, about page)"

WEBSITE_STATUS = {
    "ok": "Read",
    "not_checked": "Not checked",
    "no_website": "No website listed",
    "directory": "Directory or social media link (not visited)",
    "directory_redirect": "Forwards to a directory or social media page (not followed)",
    "robots_blocked": "The site asks robots not to read it (respected)",
    "unreachable": "Couldn't reach the website",
    "http_error": "The website showed an error page",
    "not_html": "Not a normal web page",
    "error": "Something went wrong reading the website",
}


@_field("website_status", WEBSITE, "Whether the website was read, in plain words.")
def _website_status(lead: Lead) -> object:
    return WEBSITE_STATUS.get(lead.website.status, lead.website.status)


@_field("website_read", WEBSITE, "The web address the tool read (after any forwarding).")
def _website_read(lead: Lead) -> object:
    return lead.website.final_url if lead.website.loaded else ""


@_field("website_builder", WEBSITE, "Website builder (Wix, Squarespace...) when the site is on a shared address.")
def _website_builder(lead: Lead) -> object:
    return lead.website.platform


@_field("phone_shown", WEBSITE, "Is a phone number shown? Yes / No / Unknown.")
def _phone_shown(lead: Lead) -> object:
    return _yes_no(lead, lead.website.phone_shown)


@_field("contact_form", WEBSITE, "Is there a contact form? Yes / No / Unknown.")
def _contact_form(lead: Lead) -> object:
    return _yes_no(lead, lead.website.contact_form)


@_field("online_booking", WEBSITE, "Can customers book online? Yes / No / Unknown.")
def _online_booking(lead: Lead) -> object:
    return _yes_no(lead, lead.website.online_booking)


@_field("online_booking_detail", WEBSITE, "The booking system or button that was found.")
def _online_booking_detail(lead: Lead) -> object:
    return _found_detail(lead, lead.website.online_booking)


@_field("chat_widget", WEBSITE, "Is there a chat box on the website? Yes / No / Unknown.")
def _chat_widget(lead: Lead) -> object:
    return _yes_no(lead, lead.website.chat_widget)


@_field("chat_widget_detail", WEBSITE, "The chat service that was found.")
def _chat_widget_detail(lead: Lead) -> object:
    return _found_detail(lead, lead.website.chat_widget)


@_field("after_hours", WEBSITE, 'Does the site claim "24/7" or after-hours service? Yes / No / Unknown.')
def _after_hours(lead: Lead) -> object:
    return _yes_no(lead, lead.website.after_hours)


@_field("after_hours_quote", WEBSITE, 'Their own words, e.g. "24/7 Emergency Plumbing".')
def _after_hours_quote(lead: Lead) -> object:
    return _quote(lead, lead.website.after_hours)


@_field("emergency_service", WEBSITE, "Does the site mention emergency service? Yes / No / Unknown.")
def _emergency_service(lead: Lead) -> object:
    return _yes_no(lead, lead.website.emergency_service)


@_field("emergency_quote", WEBSITE, "Their own words about emergencies.")
def _emergency_quote(lead: Lead) -> object:
    return _quote(lead, lead.website.emergency_service)


@_field("answering_service", WEBSITE, "Does the site mention an answering service or live receptionist? Yes / No / Unknown.")
def _answering_service(lead: Lead) -> object:
    return _yes_no(lead, lead.website.answering_service)


@_field("answering_quote", WEBSITE, "Their own words about answering calls.")
def _answering_quote(lead: Lead) -> object:
    return _quote(lead, lead.website.answering_service)


@_field("reviews_link", WEBSITE, "Does the site link to its reviews? Yes / No / Unknown.")
def _reviews_link(lead: Lead) -> object:
    return _yes_no(lead, lead.website.reviews_link)


@_field("reviews_link_detail", WEBSITE, "Where the reviews link goes (Google, Yelp, their own page...).")
def _reviews_link_detail(lead: Lead) -> object:
    return _found_detail(lead, lead.website.reviews_link)


# --------------------------------------------------------------------------
# Email settings
# --------------------------------------------------------------------------

EMAIL = "Email settings (public DNS records only)"

EMAIL_CHECK_STATUS = {
    "checked": "Checked",
    "skipped": "Not checked",
    "domain_not_found": "Domain doesn't exist",
    "lookup_failed": "Lookups failed",
}


@_field("email_domain", EMAIL, "The domain whose email settings were checked.")
def _email_domain(lead: Lead) -> object:
    return lead.email.domain


@_field("email_check", EMAIL, "Checked / Not checked / Domain doesn't exist / Lookups failed.")
def _email_check(lead: Lead) -> object:
    return EMAIL_CHECK_STATUS.get(lead.email.status, lead.email.status)


@_field("email_provider", EMAIL, "Who handles their email (Google Workspace, Microsoft 365...).")
def _email_provider(lead: Lead) -> object:
    mx = lead.email.mx
    if not _checked(lead) or mx is None:
        return ""
    if mx.status == "found":
        if mx.provider.startswith("Other") and mx.hosts:
            return "Own mail server (%s)" % mx.hosts[0]
        return mx.provider
    return {"none": "No email set up", "null_mx": "Takes no email", "error": "Couldn't check"}.get(mx.status, "")


@_field("fake_email_protection", EMAIL, "DMARC in plain words: None / Watching only / Partly on / On / Couldn't check.")
def _fake_email_protection(lead: Lead) -> object:
    dmarc = lead.email.dmarc
    if not _checked(lead) or dmarc is None:
        return ""
    if dmarc.status == "none":
        return "None"
    if dmarc.status == "watching":
        if dmarc.pct == 0 and dmarc.policy in ("quarantine", "reject"):
            return "Watching only (%s at pct=0)" % dmarc.policy
        return "Watching only"
    if dmarc.status == "on":
        if dmarc.pct is not None and dmarc.pct < 100:
            return "Partly on (%s, %d%%)" % (dmarc.policy, dmarc.pct)
        return "On (%s)" % dmarc.policy
    return "Couldn't check"


@_field("dmarc_record", EMAIL, "The DMARC record as published.")
def _dmarc_record(lead: Lead) -> object:
    return lead.email.dmarc.record if _checked(lead) and lead.email.dmarc else ""


@_field("spf", EMAIL, "Approved-senders list (SPF): OK / Missing / Broken / Couldn't check.")
def _spf(lead: Lead) -> object:
    spf = lead.email.spf
    if not _checked(lead) or spf is None:
        return ""
    if spf.status == "ok":
        return "OK, but approves everyone (+all)" if spf.allows_anyone else "OK"
    return {"missing": "Missing", "broken": "Broken", "error": "Couldn't check"}.get(spf.status, spf.status)


@_field("spf_problem", EMAIL, "What is wrong with the SPF record, in plain words.")
def _spf_problem(lead: Lead) -> object:
    spf = lead.email.spf
    if not _checked(lead) or spf is None:
        return ""
    if spf.status in ("missing", "broken", "error"):
        return " ".join(spf.problems)
    if spf.allows_anyone:
        return "It ends in '+all', which approves every server in the world."
    return ""


@_field("spf_record", EMAIL, "The SPF record as published.")
def _spf_record(lead: Lead) -> object:
    return lead.email.spf.record if _checked(lead) and lead.email.spf else ""


@_field("dkim", EMAIL, "Email signature (DKIM): Found, or Not confirmed. Not confirmed is not a problem.")
def _dkim(lead: Lead) -> object:
    dkim = lead.email.dkim
    if not _checked(lead) or dkim is None:
        return ""
    if dkim.status == "found":
        return "Found (%s)" % ", ".join(dkim.selectors) if dkim.selectors else "Found"
    return "Not confirmed"


# --------------------------------------------------------------------------
# For your tracker
# --------------------------------------------------------------------------

TRACKER = "For your tracker"


@_field("contact_role", TRACKER, '"Owner" when the sentence that names them says they are the owner, else blank.')
def _contact_role(lead: Lead) -> object:
    return tracker.contact_role(lead.website)


@_field("email_found_on", TRACKER, "The web address of the page the published email address was found on.")
def _email_found_on(lead: Lead) -> object:
    return lead.website.public_email_url if lead.website.public_email else ""


@_field("by_hand_note", TRACKER,
        'How customers reach them now, from the website, e.g. "No online booking, no chat, phone and contact form only."')
def _by_hand_note(lead: Lead) -> object:
    return tracker.by_hand_note(lead.website)


@_field("problems_found", TRACKER,
        'The email check results in plain words, e.g. "No fake-email protection. Typo in SPF." (never DKIM).')
def _problems_found(lead: Lead) -> object:
    return tracker.problems_found(lead.email)


@_field("recommended_package", TRACKER,
        '"Email Fix" or "Never Miss a Job", whichever fit score is higher (Email Fix when tied).')
def _recommended_package(lead: Lead) -> object:
    return tracker.recommended_package(lead.email_fix, lead.never_miss)


@_field("fit_score_1_to_5", TRACKER,
        "The higher of the two scores on a 1-5 scale: 85+ = 5, 70-84 = 4, 45-69 = 3, 20-44 = 2, under 20 = 1, "
        "blank when both are Unknown.")
def _fit_score_1_to_5(lead: Lead) -> object:
    return tracker.fit_score_1_to_5(lead.email_fix, lead.never_miss)


@_field("proof_link", TRACKER,
        "https://s4dcorp.com/?d=DOMAIN&n=FIRSTNAME, without &n= when the owner's first name isn't known; "
        "blank when they have no domain of their own.")
def _proof_link(lead: Lead) -> object:
    return tracker.proof_link(lead)


@_field("email_body", TRACKER, "The greeting and the first line, ready for you to finish the email.")
def _email_body(lead: Lead) -> object:
    return tracker.email_body(lead)


@_field("fit_notes", TRACKER,
        "Both fit scores with their reasons, and the sentence the owner's name came from (one per line).")
def _fit_notes(lead: Lead) -> object:
    return tracker.tracker_notes(lead)


# --------------------------------------------------------------------------
# Other
# --------------------------------------------------------------------------

OTHER = "Other"


@_field("notes", OTHER, "Anything worth knowing about the row: pages that couldn't be read, lookups that failed...")
def _notes(lead: Lead) -> object:
    notes: List[str] = []
    for note in list(lead.notes) + list(lead.website.notes) + list(lead.email.notes):
        if note and note not in notes:
            notes.append(note)
    return " | ".join(notes)


@_field("checked_at", OTHER, "When the row was checked.")
def _checked_at(lead: Lead) -> object:
    return lead.checked_at


# --------------------------------------------------------------------------
# Writing the CSV
# --------------------------------------------------------------------------


def cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (list, tuple)):
        return ", ".join(str(item) for item in value if item)
    return str(value)


def safe_cell(text: str) -> str:
    """Stop spreadsheet apps from treating website text as a formula."""
    return "'" + text if text.startswith(FORMULA_START) else text


def field_value(name: str, lead: Lead) -> str:
    """The text of one field for one lead, as it goes into the CSV."""
    field = FIELDS[name]
    text = cell_text(field.get(lead))
    return text if field.from_input else safe_cell(text)


def normalize_field_name(name: str) -> str:
    """"Email Fix Score" or "email-fix-score" -> "email_fix_score"; keeps "input: X" as it is."""
    stripped = name.strip()
    if stripped.lower().startswith(INPUT_PREFIX):
        return INPUT_PREFIX + " " + stripped[len(INPUT_PREFIX):].strip()
    return "_".join(stripped.lower().replace("-", " ").split())


def text_of(name: str) -> Optional[str]:
    """'text: New' -> 'New'; '' (a blank column) -> ''; None for a normal field."""
    stripped = name.strip()
    if not stripped:
        return ""
    if stripped.lower().startswith(TEXT_PREFIX):
        return stripped[len(TEXT_PREFIX):].strip()
    return None


def input_column_of(name: str) -> Optional[str]:
    """'input: Status' -> 'Status' (None for a normal field)."""
    if name.strip().lower().startswith(INPUT_PREFIX):
        return name.strip()[len(INPUT_PREFIX):].strip()
    return None


@dataclass
class ColumnPlan:
    """The columns of the results CSV: their titles and how to fill them."""

    titles: List[str]
    getters: List[Callable[[Lead], str]]

    def row(self, lead: Lead) -> List[str]:
        return [get(lead) for get in self.getters]


def _input_getter(header: str) -> Callable[[Lead], str]:
    return lambda lead: lead.business.original.get(header, "")


def _field_getter(name: str) -> Callable[[Lead], str]:
    return lambda lead: field_value(name, lead)


def _text_getter(text: str) -> Callable[[Lead], str]:
    text = safe_cell(text)
    return lambda lead: text


def plan_columns(
    columns: Sequence[Tuple[str, str]],
    input_headers: Sequence[str] = (),
    keep_other_input_columns: bool = False,
    already_used: Iterable[str] = (),
) -> ColumnPlan:
    """Work out the columns from the settings.

    columns: (title, field) pairs; a field "input: Status" copies that
    input column, "text: New" writes that text in every row and "" leaves
    the column blank. With keep_other_input_columns, every input column not
    used yet (already_used: the columns read as name, website, niche and
    city) is added at the end, so nothing from the tracker is lost.
    """
    titles: List[str] = []
    getters: List[Callable[[Lead], str]] = []
    used = set(already_used)
    for title, name in columns:
        header = input_column_of(name)
        text = text_of(name)
        if header is not None:
            used.add(header)
            getters.append(_input_getter(header))
        elif text is not None:
            getters.append(_text_getter(text))
        else:
            name = normalize_field_name(name)
            if name not in FIELDS:
                raise KeyError(name)
            getters.append(_field_getter(name))
        titles.append(title)
    if keep_other_input_columns:
        for header in input_headers:
            if header in used:
                continue
            title = header if header not in titles else "%s (from your CSV)" % header
            titles.append(title)
            getters.append(_input_getter(header))
    return ColumnPlan(titles, getters)


class LeadCsvWriter:
    """Writes each finished row straight away.

    If a run is stopped half way, the rows done so far are already saved.
    The file is UTF-8 with a byte-order mark, so Excel on a Mac shows
    accents correctly; Google Sheets reads it as is.
    """

    def __init__(self, path: Union[str, Path], plan: ColumnPlan):
        self.path = Path(path)
        self.plan = plan
        self.rows = 0
        self._handle = open(self.path, "w", encoding="utf-8-sig", newline="")
        self._writer = csv.writer(self._handle)
        self._writer.writerow(plan.titles)
        self._handle.flush()

    def write(self, lead: Lead) -> None:
        self._writer.writerow(self.plan.row(lead))
        self._handle.flush()
        self.rows += 1

    def close(self) -> None:
        if not self._handle.closed:
            self._handle.close()

    def __enter__(self) -> "LeadCsvWriter":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


# --------------------------------------------------------------------------
# The list of fields, for FIELDS.md and --list-fields
# --------------------------------------------------------------------------


def fields_markdown() -> str:
    lines = [
        "# Fields you can put in the results CSV",
        "",
        "Each line of the `[columns]` part (your tracker CSV) or the `[details_columns]`",
        "part (the full details CSV) of `leadfinder.toml` puts one of these fields in a",
        "column: `\"Column title\" = \"field\"`. You can also copy a",
        "column of your input CSV as it is with `\"Status\" = \"input: Status\"`, write the",
        "same text in every row with `\"Status\" = \"text: New\"`, or leave a column",
        "blank with `\"Lead ID\" = \"\"`.",
        "",
        "This list is made from the code (`./leadfinder.sh --list-fields` shows it too).",
    ]
    groups: Dict[str, List[Field]] = {}
    for field in FIELDS.values():
        groups.setdefault(field.group, []).append(field)
    for group, fields in groups.items():
        lines += ["", "## " + group, "", "| Field | What it holds |", "| --- | --- |"]
        lines += ["| `%s` | %s |" % (field.name, field.description.replace("|", "\\|")) for field in fields]
    return "\n".join(lines) + "\n"
