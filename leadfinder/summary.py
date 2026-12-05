"""The short summary at the end of a run.

It is printed on screen and saved next to the results, for example
my-data/tracker-summary-20261205-1403.txt.
"""

from __future__ import annotations

from collections import Counter
from typing import Iterable, List, Optional, Sequence, Tuple

from .models import Lead

FIT_LABELS = ("High", "Medium", "Low", "Not a fit", "Unknown")
SIGNALS = (
    ("phone_shown", "Phone number shown"),
    ("contact_form", "Contact form"),
    ("online_booking", "Online booking"),
    ("chat_widget", "Website chat"),
    ("after_hours", "24/7 or after-hours claim"),
    ("emergency_service", "Emergency service"),
    ("reviews_link", "Link to reviews"),
)
NOT_READ = (
    ("no_website", "no website listed"),
    ("directory", "directory or social media link"),
    ("directory_redirect", "forwards to a directory"),
    ("robots_blocked", "robots.txt said no"),
    ("unreachable", "couldn't reach"),
    ("http_error", "error page"),
    ("not_html", "not a web page"),
    ("error", "something went wrong"),
    ("not_checked", "not checked"),
)
NOT_CHECKED = (
    ("no_own_domain", "no domain of their own"),
    ("no_website", "no website"),
    ("directory", "directory or social link only"),
    ("not_requested", "email check switched off"),
)
SPF_KINDS = (
    ("typo", "typo"),
    ("multiple", "more than one list"),
    ("syntax", "mistake in the list"),
    ("malformed", "doesn't start right"),
    ("too_many_lookups", "too long"),
    ("include_missing", "points to a missing list"),
    ("include_broken", "points to a broken list"),
    ("loop", "goes round in a loop"),
)


def count_leads(leads: Iterable[Lead]) -> Counter:
    """Everything the summary counts, by name."""
    counts: Counter = Counter()
    for lead in leads:
        counts["businesses"] += 1
        email = lead.email
        if email.status == "checked":
            counts["email_checked"] += 1
            dmarc, spf = email.dmarc, email.spf
            if dmarc is not None:
                if dmarc.status == "on" and dmarc.pct is not None and dmarc.pct < 100:
                    counts["dmarc_partly"] += 1
                else:
                    counts["dmarc_" + dmarc.status] += 1
            if spf is not None:
                counts["spf_" + spf.status] += 1
                if spf.status == "broken":
                    counts["spf_broken_" + (spf.problem_kind or "syntax")] += 1
                if spf.status == "ok" and spf.allows_anyone:
                    counts["spf_anyone"] += 1
            if email.dkim is not None and email.dkim.status == "found":
                counts["dkim_found"] += 1
        elif email.status == "skipped":
            counts["email_skipped_" + (email.skip_kind or "not_requested")] += 1
        else:
            counts["email_" + email.status] += 1

        site = lead.website
        if site.loaded:
            counts["website_read"] += 1
            for name, _ in SIGNALS:
                if getattr(site, name).value:
                    counts[name] += 1
            if site.public_email:
                counts["public_email"] += 1
            if site.owner_first_name:
                counts["owner_first_name"] += 1
        else:
            counts["website_" + site.status] += 1
        counts["email_fix_" + lead.email_fix.label] += 1
        counts["never_miss_" + lead.never_miss.label] += 1
    return counts


def duration(seconds: float) -> str:
    seconds = int(round(seconds))
    if seconds < 60:
        return "%d s" % seconds
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return "%d min %d s" % (minutes, seconds)
    hours, minutes = divmod(minutes, 60)
    return "%d h %d min" % (hours, minutes)


def _table(rows: Sequence[Tuple[str, int, str]]) -> List[str]:
    width = max(len(label) for label, _, _ in rows)
    lines = []
    for label, number, extra in rows:
        line = "  %s  %3d" % (label.ljust(width), number)
        lines.append(line + ("   (%s)" % extra if extra else ""))
    return lines


def _parts(counts: Counter, prefix: str, names: Sequence[Tuple[str, str]]) -> str:
    return ", ".join("%s %d" % (label, counts[prefix + key]) for key, label in names if counts[prefix + key])


def _best(leads: Sequence[Lead], which: str, limit: int = 5) -> str:
    rated = [lead for lead in leads if getattr(lead, which).label == "High"]
    rated.sort(key=lambda lead: (-(getattr(lead, which).score or 0), lead.business.row_number))
    if not rated:
        return "none rated High"
    shown = ["%s (%d)" % (lead.business.name or "row %d" % lead.business.row_number, getattr(lead, which).score)
             for lead in rated[:limit]]
    more = len(rated) - limit
    return ", ".join(shown) + (", and %d more" % more if more > 0 else "")


def rows_to_look_at(leads: Sequence[Lead]) -> List[str]:
    """Rows where something couldn't be checked, with what to do about it."""
    lines = []
    for lead in leads:
        problems = []
        if lead.email.status == "domain_not_found":
            problems.append("the website's domain doesn't exist - check the address in your sheet")
        elif lead.email.status == "lookup_failed":
            problems.append("the email lookups failed - try again later")
        elif lead.email.status == "checked" and "error" in (
            lead.email.spf.status if lead.email.spf else "",
            lead.email.dmarc.status if lead.email.dmarc else "",
        ):
            problems.append("some email lookups failed - try again later")
        if lead.website.status in ("unreachable", "http_error", "error") and lead.email.status != "domain_not_found":
            problems.append("couldn't read the website")
        if problems:
            name = lead.business.name or lead.business.website
            lines.append("Row %d, %s: %s." % (lead.business.row_number, name, "; ".join(problems)))
    return lines


def format_summary(
    leads: Sequence[Lead],
    input_name: str = "",
    output_name: str = "",
    seconds: Optional[float] = None,
    notes: Sequence[str] = (),
    stopped_early: bool = False,
) -> str:
    counts = count_leads(leads)
    total = counts["businesses"]
    lines = ["S4D Lead Finder - summary", ""]
    if input_name:
        lines.append("Input:   %s" % input_name)
    if output_name:
        lines.append("Results: %s" % output_name)
    took = " in %s" % duration(seconds) if seconds is not None else ""
    lines.append("Checked %d business%s%s. No emails were sent." % (total, "" if total == 1 else "es", took))
    if stopped_early:
        lines.append("The run was stopped early: the results hold the rows finished before that.")

    lines += ["", "Email settings (checked for %d of %d)" % (counts["email_checked"], total)]
    broken_kinds = _parts(counts, "spf_broken_", SPF_KINDS)
    lines += _table([
        ("No fake-email protection (DMARC)", counts["dmarc_none"], ""),
        ("Fake-email protection only watching", counts["dmarc_watching"], ""),
        ("Fake-email protection only partly on", counts["dmarc_partly"], ""),
        ("Fake-email protection on", counts["dmarc_on"], ""),
        ("Approved-senders list (SPF) missing", counts["spf_missing"], ""),
        ("Approved-senders list (SPF) broken", counts["spf_broken"], broken_kinds),
        ("SPF approves everyone (+all)", counts["spf_anyone"], ""),
        ("Email signature (DKIM) confirmed", counts["dkim_found"], "not confirmed is not a problem"),
    ])
    couldnt = _parts(counts, "", (("dmarc_error", "fake-email protection"), ("spf_error", "approved-senders list")))
    if couldnt:
        lines.append("  Couldn't check: %s (try again later)" % couldnt)
    not_checked = ", ".join(
        part
        for part in (
            _parts(counts, "email_skipped_", NOT_CHECKED),
            "domain doesn't exist %d" % counts["email_domain_not_found"] if counts["email_domain_not_found"] else "",
            "lookups failed %d" % counts["email_lookup_failed"] if counts["email_lookup_failed"] else "",
        )
        if part
    )
    if not_checked:
        lines.append("  Not checked: %s" % not_checked)

    lines += ["", "Websites (read for %d of %d)" % (counts["website_read"], total)]
    lines += _table(
        [(label, counts[name], "") for name, label in SIGNALS]
        + [("Published email address", counts["public_email"], ""), ("Owner first name", counts["owner_first_name"], "")]
    )
    not_read = _parts(counts, "website_", NOT_READ)
    if not_read:
        lines.append("  Not read: %s" % not_read)

    lines += ["", "Fit                 " + "  ".join(FIT_LABELS)]
    for title, prefix in (("Email Fix", "email_fix_"), ("Never Miss a Job", "never_miss_")):
        cells = ["%*d" % (len(label), counts[prefix + label]) for label in FIT_LABELS]
        lines.append("  %-18s%s" % (title, "  ".join(cells)))
    lines += [
        "",
        "Best Email Fix leads:        %s" % _best(leads, "email_fix"),
        "Best Never Miss a Job leads: %s" % _best(leads, "never_miss"),
    ]

    look_at = rows_to_look_at(leads)
    if look_at:
        lines += ["", "Rows to look at"]
        lines += ["  " + line for line in look_at[:10]]
        if len(look_at) > 10:
            lines.append("  ...and %d more (see the Notes column)." % (len(look_at) - 10))
    if notes:
        lines += ["", "Notes"] + ["  " + note for note in notes]
    return "\n".join(lines) + "\n"
