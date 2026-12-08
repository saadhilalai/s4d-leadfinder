"""The extra columns of your Google Sheet tracker, worked out from a lead.

Each function returns plain text for one column, or "" when there is
nothing to say (a blank cell).
"""

from __future__ import annotations

import re
from typing import List, Optional
from urllib.parse import quote

from .models import EmailCheck, Fit, Lead, WebsiteCheck
from .outreach import claim_phrase

PROOF_PAGE = "https://s4dcorp.com/"
EMAIL_FIX = "Email Fix"
NEVER_MISS = "Never Miss a Job"

_OWNER_WORDS_RE = re.compile(r"\b(?:co-?)?owners?\b|\bowned\b|\bproprietor\b", re.IGNORECASE)


def _sentence(parts: List[str]) -> str:
    text = ", ".join(part for part in parts if part)
    return text[0].upper() + text[1:] + "." if text else ""


# --------------------------------------------------------------------------
# Contact
# --------------------------------------------------------------------------


def contact_role(website: WebsiteCheck) -> str:
    """'Owner' only when the sentence that named them says they own the business."""
    if website.owner_first_name and _OWNER_WORDS_RE.search(website.owner_evidence or ""):
        return "Owner"
    return ""


# --------------------------------------------------------------------------
# What they do by hand now
# --------------------------------------------------------------------------


def by_hand_note(website: WebsiteCheck) -> str:
    """How customers reach them today, from the website signals.

    For example: "No online booking, no chat, phone and contact form only."
    Things the website didn't show clearly are left out.
    """
    if not website.loaded:
        return ""
    booking, chat = website.online_booking.value, website.chat_widget.value
    parts: List[str] = []
    if booking is not None:
        parts.append("online booking" if booking else "no online booking")
    if chat is not None:
        parts.append("website chat" if chat else "no chat")
    ways = [name for name, signal in (("phone", website.phone_shown), ("contact form", website.contact_form))
            if signal.value]
    if ways:
        only = booking is False and chat is False
        parts.append(" and ".join(ways) + (" only" if only else ""))
    if website.phone_shown.value is False:
        parts.append("no phone number shown")
    if website.answering_service.value:
        parts.append("mentions an answering service")
    if website.after_hours.value:
        parts.append("advertises %s" % claim_phrase(website.after_hours.quote))
    if not parts:
        return "Couldn't tell from the website."
    return _sentence(parts)


# --------------------------------------------------------------------------
# Problems we found (the email checks)
# --------------------------------------------------------------------------

_SPF_BROKEN = {
    "typo": "Typo in SPF.",
    "multiple": "More than one SPF record.",
    "too_many_lookups": "SPF too long (over 10 lookups).",
}


def problems_found(email: EmailCheck) -> str:
    """The email check results in plain words, e.g. "No fake-email protection. Typo in SPF."

    The email signature (DKIM) is never listed: not confirming it is not a problem.
    """
    if email.status == "domain_not_found":
        return "The website's domain doesn't exist."
    if email.status == "lookup_failed":
        return "Couldn't check (the lookups failed)."
    if email.status != "checked":
        return ""
    problems: List[str] = []
    dmarc = email.dmarc
    if dmarc is not None:
        if dmarc.status == "none":
            problems.append("No fake-email protection.")
        elif dmarc.status == "watching":
            problems.append("Fake-email protection only watching.")
        elif dmarc.status == "on" and dmarc.pct is not None and dmarc.pct < 100:
            problems.append("Fake-email protection only partly on.")
        elif dmarc.status == "error":
            problems.append("Couldn't check fake-email protection.")
    spf = email.spf
    if spf is not None:
        if spf.status == "missing":
            problems.append("SPF missing.")
        elif spf.status == "broken":
            problems.append(_SPF_BROKEN.get(spf.problem_kind, "SPF broken."))
        elif spf.status == "ok" and spf.allows_anyone:
            problems.append("SPF approves everyone (+all).")
        elif spf.status == "error":
            problems.append("Couldn't check SPF.")
    return " ".join(problems) or "None found."


# --------------------------------------------------------------------------
# Package, score and links
# --------------------------------------------------------------------------


def recommended_package(email_fix: Fit, never_miss: Fit) -> str:
    """The offer with the higher fit score; Email Fix when they are tied."""
    if email_fix.score is None and never_miss.score is None:
        return ""
    if never_miss.score is None:
        return EMAIL_FIX
    if email_fix.score is None:
        return NEVER_MISS
    return EMAIL_FIX if email_fix.score >= never_miss.score else NEVER_MISS


def best_score(email_fix: Fit, never_miss: Fit) -> Optional[int]:
    scores = [fit.score for fit in (email_fix, never_miss) if fit.score is not None]
    return max(scores) if scores else None


def fit_score_1_to_5(email_fix: Fit, never_miss: Fit) -> str:
    """The higher 0-100 score on a 1-5 scale: 85+ = 5, 70-84 = 4, 45-69 = 3, 20-44 = 2, under 20 = 1."""
    score = best_score(email_fix, never_miss)
    if score is None:
        return ""
    for floor, stars in ((85, 5), (70, 4), (45, 3), (20, 2)):
        if score >= floor:
            return str(stars)
    return "1"


def proof_domain(email: EmailCheck) -> str:
    """Their own domain, when there is one that exists."""
    if not email.domain or email.status == "domain_not_found":
        return ""
    return email.domain.lower()


def proof_link(lead: Lead) -> str:
    """https://s4dcorp.com/?d=DOMAIN&n=FIRSTNAME (no &n= without a real first name)."""
    domain = proof_domain(lead.email)
    if not domain:
        return ""
    link = "%s?d=%s" % (PROOF_PAGE, quote(domain, safe=".-"))
    if lead.website.owner_first_name:
        link += "&n=%s" % quote(lead.website.owner_first_name, safe="")
    return link


# --------------------------------------------------------------------------
# Email and notes
# --------------------------------------------------------------------------


def email_body(lead: Lead) -> str:
    """The greeting and the first line; you write the rest."""
    if not lead.outreach.first_line:
        return ""
    return "%s\n\n%s" % (lead.outreach.greeting, lead.outreach.first_line)


def _fit_line(offer: str, fit: Fit) -> str:
    score = "" if fit.score is None else " (%d)" % fit.score
    return "%s: %s%s - %s" % (offer, fit.label, score, fit.reason)


def tracker_notes(lead: Lead) -> str:
    """Both fit scores with their reasons, and the sentence the owner's name came from."""
    lines = [_fit_line(EMAIL_FIX, lead.email_fix), _fit_line(NEVER_MISS, lead.never_miss)]
    if lead.website.owner_first_name and lead.website.owner_evidence:
        lines.append("Owner name: %s" % lead.website.owner_evidence)
    return "\n".join(lines)
