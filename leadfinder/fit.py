"""How good a lead is for each offer, with the reason in plain words.

Email Fix ($250): sets up the email settings that stop other people
sending email in the business's name (DMARC) and that help the
business's own email arrive (SPF).

Never Miss a Job ($495 setup + $297/month): an AI receptionist that
answers the phone when the business can't.

Scores run from 0 to 100: 70 and up is High, 45-69 Medium, 20-44 Low,
under 20 Not a fit. "Unknown" (no score) means there wasn't enough to
go on. The email signature check (DKIM) never counts against a lead:
not finding one only means "not confirmed".
"""

from __future__ import annotations

import re
from typing import List, Optional

from .models import Business, EmailCheck, Fit, Signal, WebsiteCheck

HIGH, MEDIUM, LOW = 70, 45, 20

URGENT_TRADE_RE = re.compile(
    r"plumb|hvac|\bheat|air\s*condition|\ba/?c\b|cooling|electric|locksmith|\block|garage\s*door|\broof"
    r"|\btow(?:ing)?\b|water\s*damage|restoration|\bflood|\btree|\bpest|exterminat|termite|septic|sewer"
    r"|\bdrain|appliance|emergency",
    re.IGNORECASE,
)


def label_for(score: Optional[int]) -> str:
    if score is None:
        return "Unknown"
    if score >= HIGH:
        return "High"
    if score >= MEDIUM:
        return "Medium"
    if score >= LOW:
        return "Low"
    return "Not a fit"


def _fit(score: int, reasons: List[str]) -> Fit:
    score = max(0, min(100, score))
    return Fit(score, label_for(score), " ".join(reasons))


def _sentence(text: str) -> str:
    text = text.strip()
    return text if text.endswith((".", "?", "!")) else text + "."


def _lower_first(text: str) -> str:
    """'It points to...' -> 'it points to...' (but 'SPF...' stays as it is)."""
    if not text or (len(text) > 1 and text[1].isupper()):
        return text
    return text[0].lower() + text[1:]


# --------------------------------------------------------------------------
# Email Fix
# --------------------------------------------------------------------------


def uses_email(email: EmailCheck, website: Optional[WebsiteCheck] = None) -> bool:
    """True when the business is known to use email on its domain.

    Either the domain has a mail server, or their website publishes an
    address on it. Only then is it fair to say "your emails can land in
    spam".
    """
    if email.mx is not None and email.mx.status == "found":
        return True
    if website is None or not email.domain:
        return False
    return website.public_email.lower().endswith("@" + email.domain.lower())


def _email_provider(email: EmailCheck, website: Optional[WebsiteCheck]) -> str:
    mx = email.mx
    if mx is not None and mx.status == "found":
        if mx.provider.startswith("Other") and mx.hosts:
            return "mail goes to %s" % mx.hosts[0]
        return mx.provider or "mail goes to %s" % ", ".join(mx.hosts)
    return "they publish %s" % (website.public_email if website else "an address on it")


def spf_problem_reason(email: EmailCheck, sends_email: bool = True) -> str:
    """The approved-senders list (SPF) problem in plain words ('' if none)."""
    spf = email.spf
    if spf is None:
        return ""
    effect = " Their own emails can land in spam." if sends_email else ""
    if spf.status == "missing":
        return "No approved-senders list (SPF)." + effect
    if spf.status == "broken":
        problem = spf.problems[0] if spf.problems else "it has a mistake"
        return "Approved-senders list (SPF) is broken: %s%s" % (_sentence(_lower_first(problem)), effect)
    if spf.status == "ok" and spf.allows_anyone:
        return "Approved-senders list (SPF) ends in '+all', which approves every server in the world."
    return ""


def email_fix_fit(email: EmailCheck, website: Optional[WebsiteCheck] = None) -> Fit:
    """Fit for the Email Fix, from the domain's public DNS records."""
    if email.status == "skipped":
        if email.skip_kind == "no_own_domain":
            return Fit(0, "Not a fit", email.skipped_reason or "No email domain of their own to fix.")
        return Fit(None, "Unknown", email.skipped_reason or "Their email setup wasn't checked.")
    if email.status == "domain_not_found":
        return Fit(None, "Unknown", "%s doesn't exist, so there's nothing to check. Check the website address in the sheet." % email.domain)
    if email.status == "lookup_failed" or email.spf is None or email.dmarc is None or email.mx is None:
        return Fit(None, "Unknown", "The email settings couldn't be looked up. Try this one again later.")

    spf, dmarc, mx = email.spf, email.dmarc, email.mx
    sends_email = uses_email(email, website)
    score = 0
    reasons: List[str] = []
    couldnt_check: List[str] = []

    if dmarc.status == "none":
        score += 55
        reasons.append("No fake-email protection (DMARC): anyone can send email that looks like it came from %s." % email.domain)
    elif dmarc.status == "watching":
        score += 35
        reasons.append("Fake-email protection (DMARC) is only set to watch, so fake emails still get delivered.")
    elif dmarc.status == "on" and dmarc.pct is not None and dmarc.pct < 100:
        score += 20
        reasons.append("Fake-email protection (DMARC) is only switched on for part of their email (%d%%)." % dmarc.pct)
    elif dmarc.status == "error":
        couldnt_check.append("fake-email protection (DMARC)")

    if spf.status in ("missing", "broken"):
        # Matters most when they send email from the domain; otherwise it
        # only helps stop fake emails.
        score += 30 if sends_email else 10
        reasons.append(spf_problem_reason(email, sends_email))
    elif spf.status == "ok" and spf.allows_anyone:
        score += 25
        reasons.append(spf_problem_reason(email, sends_email))
    elif spf.status == "error":
        couldnt_check.append("approved-senders list (SPF)")

    if score == 0:
        if couldnt_check:
            return Fit(None, "Unknown", "Couldn't check the %s. Try this one again later." % " or ".join(couldnt_check))
        if mx.status == "null_mx":
            return Fit(0, "Not a fit", "Already protected, and the domain says it takes no email.")
        return Fit(0, "Not a fit", "Already protected: fake emails are blocked and the approved-senders list (SPF) works.")

    if sends_email:
        score += 15
        reasons.append("They use email on this domain (%s)." % _email_provider(email, website))
    elif mx.status == "null_mx":
        score -= 30
        reasons.append("The domain says it takes no email, so this matters less to them.")
    elif mx.status == "none":
        score -= 25
        reasons.append("No email is set up on this domain, so this matters less to them.")
    if couldnt_check:
        reasons.append("Couldn't check the %s." % " or ".join(couldnt_check))
    return _fit(score, reasons)


# --------------------------------------------------------------------------
# Never Miss a Job
# --------------------------------------------------------------------------

NOT_READ_REASONS = {
    "no_website": "No website listed",
    "directory": "Only a directory or social media page is listed",
    "directory_redirect": "Their website forwards to a social media or directory page",
    "robots_blocked": "Their website asks robots not to read it",
    "unreachable": "Their website couldn't be reached",
    "http_error": "Their website showed an error page",
    "not_html": "Their website address doesn't lead to a normal web page",
    "not_checked": "The website wasn't checked",
}


def is_urgent_trade(niche: str) -> bool:
    """Trades whose customers often call with an urgent problem."""
    return bool(URGENT_TRADE_RE.search(niche or ""))


def _short(signal: Signal) -> str:
    """'Podium chat on the homepage' -> 'Podium chat'."""
    return signal.detail.rsplit(" on ", 1)[0]


SIGNAL_NAMES = (
    ("phone_shown", "phone number"),
    ("contact_form", "contact form"),
    ("online_booking", "online booking"),
    ("chat_widget", "chat"),
    ("after_hours", "after-hours claims"),
)


def never_miss_fit(business: Business, website: WebsiteCheck) -> Fit:
    """Fit for the AI receptionist, from what the website shows."""
    urgent = is_urgent_trade(business.niche)
    trade_reason = "Urgent-call trade (%s)." % " ".join(business.niche.split()) if urgent else ""

    if not website.loaded:
        why = NOT_READ_REASONS.get(website.status, "Their website couldn't be read")
        score = 40 + (10 if urgent else 0)
        reasons = ["%s, so this is based on their trade only." % why]
        if trade_reason:
            reasons.append(trade_reason)
        return _fit(score, reasons)

    score = 40
    reasons: List[str] = []
    after_hours, emergency = website.after_hours, website.emergency_service
    if after_hours.value:
        score += 20
        if emergency.value and emergency.quote == after_hours.quote:
            reasons.append('Advertises after-hours and emergency service ("%s").' % after_hours.quote)
        else:
            reasons.append('Advertises after-hours service ("%s").' % after_hours.quote)
    if emergency.value:
        score += 15
        if not (after_hours.value and emergency.quote == after_hours.quote):
            reasons.append('Offers emergency service ("%s").' % emergency.quote)

    if website.phone_shown.value is True:
        score += 10
        reasons.append("Shows a phone number for customers to call.")
    elif website.phone_shown.value is False:
        score -= 20
        reasons.append("No phone number on the website.")

    booking, chat = website.online_booking.value, website.chat_widget.value
    if booking is False and chat is False:
        score += 15
        reasons.append("No online booking or website chat, so a phone call is the main way in.")
    else:
        if booking is True:
            score -= 10
            reasons.append("Already takes bookings online (%s)." % _short(website.online_booking))
        elif booking is False:
            score += 10
        if chat is True:
            score -= 10
            reasons.append("Already has a website chat (%s)." % _short(website.chat_widget))
        elif chat is False:
            score += 5

    if website.answering_service.value:
        score -= 25
        reasons.append('Mentions live answering ("%s").' % website.answering_service.quote)
    if trade_reason:
        score += 10
        reasons.append(trade_reason)

    unknown = [label for name, label in SIGNAL_NAMES if getattr(website, name).value is None]
    if unknown:
        reasons.append("Couldn't tell from the website: %s." % ", ".join(unknown))
    return _fit(score, reasons)
