"""Personal opening lines for each lead. Nothing is ever sent.

Written for a busy owner in their fifties: short sentences, everyday
words, no tech terms and no pressure. Every line the tool writes is
checked by check_copy() against these rules:

* never mention DKIM or "signature";
* only say emails "can land in spam" when the approved-senders list
  (SPF) is missing or broken, and the business uses email on its domain;
* never use the word "spam" in a subject line;
* no scare words, no exclamation marks and no made-up numbers;
* no tech words (SPF, DMARC, DNS, record, server...) and no long
  sentences.

The business's own words - its name, web address, trade, city and its
own claims such as "24/7 service" - are set aside before checking:
"Signature Plumbing" or "A1 Locksmith" are just names.
"""

from __future__ import annotations

import re
from typing import List, Optional

from .fit import uses_email
from .models import Business, EmailCheck, Fit, Outreach, SpfResult, WebsiteCheck
from .signals import always_open_words

QUICK_FIX = "It's a quick fix."
BOTH_QUICK = "Both are quick fixes."
MAX_SENTENCE_WORDS = 25

BANNED_WORDS = ("dkim", "signature")
SCARE_WORDS = (
    "hack", "attack", "criminal", "scam", "fraud", "danger", "urgent", "warning", "steal", "stolen",
    "phish", "breach", "victim", "lawsuit", "losing", "disaster", "risk", "threat", "vulnerab",
    "exposed", "compromis", "immediately", "act now", "too late",
)
SCARE_RE = re.compile(r"\b(?:%s)" % "|".join(re.escape(word) for word in SCARE_WORDS))
JARGON_RE = re.compile(
    r"\b(?:spf|dmarc|dns|mx|txt|records?|authenticat\w*|spoof\w*|polic(?:y|ies)|selectors?"
    r"|domains?|servers?|ip|protocols?|configur\w*|cyber\w*)\b",
    re.IGNORECASE,
)
_SUFFIX_RE = re.compile(r"[,\s]+(?:llc|l\.l\.c\.|inc\.?|incorporated|co\.|corp\.?|ltd\.?|pllc)$", re.IGNORECASE)


def display_name(name: str) -> str:
    """The name as written in the sheet, without "LLC", "Inc." and the like."""
    name = " ".join((name or "").split())
    previous = None
    while previous != name:
        previous = name
        name = _SUFFIX_RE.sub("", name).strip()
    return name


def spam_allowed(email: Optional[EmailCheck], website: Optional[WebsiteCheck] = None) -> bool:
    """May a line say emails "can land in spam"?

    Only when the approved-senders list (SPF) is missing or broken, and
    the business is known to use email on that domain.
    """
    return bool(
        email is not None
        and email.status == "checked"
        and email.spf is not None
        and email.spf.status in ("missing", "broken")
        and uses_email(email, website)
    )


# --------------------------------------------------------------------------
# Email Fix line
# --------------------------------------------------------------------------

# What is wrong with the approved-senders list (SPF), in everyday words:
# (on its own, after another sentence).
_SPF_SENTENCES = {
    "missing": (
        "The email settings for {domain} are missing a basic piece, so your emails can land in spam.",
        "A basic email setting is also missing, so your own emails can land in spam.",
    ),
    "typo": (
        "There's a small typo in the email settings for {domain}, so your emails can land in spam.",
        "There's also a small typo in your email settings, so your own emails can land in spam.",
    ),
    "multiple": (
        "The email settings for {domain} clash with each other, so your emails can land in spam.",
        "Your email settings also clash with each other, so your own emails can land in spam.",
    ),
    "too_many_lookups": (
        "The email settings for {domain} are too long for inboxes to check, so your emails can land in spam.",
        "Your email settings are also too long for inboxes to check, so your own emails can land in spam.",
    ),
    "other": (
        "There's a mistake in the email settings for {domain}, so your emails can land in spam.",
        "There's also a mistake in your email settings, so your own emails can land in spam.",
    ),
}


def _spf_sentence(spf: SpfResult, domain: str, also: bool) -> str:
    kind = "missing" if spf.status == "missing" else spf.problem_kind
    alone, after_another = _SPF_SENTENCES.get(kind, _SPF_SENTENCES["other"])
    return after_another if also else alone.format(domain=domain)


def email_fix_line(email: EmailCheck, website: Optional[WebsiteCheck] = None) -> str:
    """The opening line about their email settings ('' when there's nothing to fix)."""
    if email.status != "checked" or email.spf is None or email.dmarc is None:
        return ""
    domain, spf, dmarc = email.domain, email.spf, email.dmarc
    if dmarc.status == "none":
        first = "Right now anyone can send an email that looks like it came from %s." % domain
    elif dmarc.status == "watching":
        first = "The protection against fake emails for %s is only set to watch, so it doesn't stop them yet." % domain
    elif dmarc.status == "on" and dmarc.pct is not None and dmarc.pct < 100:
        first = "The protection against fake emails for %s is only partly switched on." % domain
    elif spf.status == "ok" and spf.allows_anyone:
        first = "Right now the email settings for %s approve anyone who sends email in your name." % domain
    else:
        first = ""

    second = ""
    if spf.status in ("missing", "broken") and uses_email(email, website):
        second = _spf_sentence(spf, domain, also=bool(first))
    if first and second:
        return " ".join((first, second, BOTH_QUICK))
    if first or second:
        return " ".join((first or second, QUICK_FIX))
    return ""


# --------------------------------------------------------------------------
# Never Miss a Job line
# --------------------------------------------------------------------------


def claim_phrase(quote: str) -> str:
    """Their own 24/7 or after-hours claim in a few words, e.g. "24/7 service"."""
    words = always_open_words(quote).lower()
    if re.search(r"24\s?(?:/|-|x)\s?7|7\s+days", words):
        return "24/7 service"
    if "24" in words:
        return "24-hour service"
    if "clock" in words or "never close" in words:
        return "round-the-clock service"
    if "day or night" in words:
        return "service day or night"
    if "holiday" in words:
        return "weekend and holiday service"
    if "night" in words:
        return "night and weekend service"
    if "evening" in words:
        return "evening and weekend service"
    return "after-hours service"


def never_miss_line(business: Business, website: WebsiteCheck, fit: Optional[Fit] = None) -> str:
    """The opening line about answering every call ('' when it isn't a fit)."""
    if fit is not None and fit.label == "Not a fit":
        return ""
    name = display_name(business.name) or "your business"
    if website.loaded and website.after_hours.value:
        return (
            "I saw that %s offers %s. We can make sure every call gets answered, even when you're busy on a job."
            % (name, claim_phrase(website.after_hours.quote))
        )
    if website.loaded and website.emergency_service.value:
        return (
            "I saw that %s handles emergency calls. We can make sure every one gets answered, even when "
            "you're busy on a job." % name
        )
    if website.loaded and website.online_booking.value:
        return (
            "I saw you already take bookings online. We can do the same for phone calls, so callers can "
            "book even when you can't pick up."
        )
    return "When someone calls %s and you can't get to the phone, we can make sure the call still gets answered." % name


# --------------------------------------------------------------------------
# Putting it together
# --------------------------------------------------------------------------

# "Plumbers" reads better as "plumbing companies".
_TRADE_FOR = {
    "plumber": "plumbing",
    "electrician": "electrical",
    "roofer": "roofing",
    "painter": "painting",
    "landscaper": "landscaping",
    "cleaner": "cleaning",
    "mover": "moving",
    "exterminator": "pest control",
    "mechanic": "auto repair",
}
_TRAILING_WORDS = ("company", "companies", "business", "businesses", "service", "services", "contractor", "contractors")


def trade_words(niche: str) -> str:
    """The trade as it reads in a sentence: "plumbing", "HVAC", "pest control"."""
    words = (niche or "").split()
    if len(words) > 1 and words[-1].lower() in _TRAILING_WORDS:
        words = words[:-1]
    if len(words) == 1:
        single = words[0].lower()
        mapped = _TRADE_FOR.get(single) or (_TRADE_FOR.get(single[:-1]) if single.endswith("s") else None)
        if mapped:
            return mapped
    return " ".join(word if word.isupper() and len(word) <= 5 else word.lower() for word in words)


def general_line(business: Business) -> str:
    name = display_name(business.name) or "your business"
    trade = trade_words(business.niche)
    city = " ".join(business.city.split())
    if trade and city:
        return "I came across %s while looking at %s companies in %s." % (name, trade, city)
    if city:
        return "I came across %s while looking at local companies in %s." % (name, city)
    if trade:
        return "I came across %s while looking at local %s companies." % (name, trade)
    return "I came across %s and wanted to reach out." % name


def pick_angle(email_fix: Fit, never_miss: Fit) -> str:
    """Lead with the offer that fits best; the Email Fix wins a tie (it rests on checked facts)."""
    email_score = email_fix.score if email_fix.score is not None else -1
    calls_score = never_miss.score if never_miss.score is not None else -1
    if email_score >= 20 and email_score >= calls_score:
        return "email_fix"
    if calls_score >= 20:
        return "never_miss"
    return "general"


def compose_outreach(
    business: Business, website: WebsiteCheck, email: EmailCheck, email_fix: Fit, never_miss: Fit
) -> Outreach:
    """Greeting, first lines and a subject line for one lead (not yet checked)."""
    name = display_name(business.name) or "your business"
    first_name = website.owner_first_name
    greeting = "Hi %s," % first_name if first_name else "Hi there,"
    line_email = email_fix_line(email, website) if (email_fix.score or 0) > 0 else ""
    line_calls = never_miss_line(business, website, never_miss)
    angle = pick_angle(email_fix, never_miss)
    if angle == "email_fix" and line_email:
        first_line, subject = line_email, "Quick question about your %s email" % email.domain
    elif angle in ("email_fix", "never_miss") and line_calls:
        angle = "never_miss"
        first_line, subject = line_calls, "Quick question about calls to %s" % name
    else:
        angle = "general"
        first_line, subject = general_line(business), "Quick question for %s" % name
    return Outreach(
        angle=angle,
        greeting=greeting,
        first_line=first_line,
        first_line_email_fix=line_email,
        first_line_never_miss=line_calls,
        subject_line=subject,
    )


def write_outreach(
    business: Business, website: WebsiteCheck, email: EmailCheck, email_fix: Fit, never_miss: Fit
) -> Outreach:
    """Greeting, first lines and a subject line for one lead, checked against the rules."""
    outreach = compose_outreach(business, website, email, email_fix, never_miss)
    if check_copy(outreach, business, website, email):
        # Never hand over a line that breaks the rules. The tests make sure
        # this can't happen; if it ever did, the plain general line is used.
        name = display_name(business.name) or "your business"
        outreach = Outreach("general", outreach.greeting, general_line(business), "", "", "Quick question for %s" % name)
    return outreach


# --------------------------------------------------------------------------
# The rule checker
# --------------------------------------------------------------------------


def _their_words(business: Business, website: WebsiteCheck, email: EmailCheck) -> List[str]:
    """The business's own words as patterns, longest first: name, web address, trade, city, claims."""
    words = [
        business.name,
        display_name(business.name),
        business.niche.strip(),
        trade_words(business.niche),
        " ".join(business.city.split()),
        email.domain,
        website.owner_first_name,
    ]
    if website.after_hours.value:
        words.append(claim_phrase(website.after_hours.quote))
    return [re.escape(word) for word in sorted({word for word in words if word}, key=len, reverse=True)]


def check_copy(outreach: Outreach, business: Business, website: WebsiteCheck, email: EmailCheck) -> List[str]:
    """Every way the outreach text breaks the writing rules (empty list: all good)."""
    problems = []
    # Whole words only: a one-letter name like "S" must not hide "spam".
    their_words = _their_words(business, website, email) or ["(?!x)x"]  # (an empty list matches nothing)
    own_words = re.compile(r"(?<!\w)(?:%s)(?!\w)" % "|".join(their_words), re.IGNORECASE)
    may_say_spam = spam_allowed(email, website)
    fields = (
        ("greeting", outreach.greeting),
        ("first line", outreach.first_line),
        ("Email Fix line", outreach.first_line_email_fix),
        ("Never Miss line", outreach.first_line_never_miss),
        ("subject line", outreach.subject_line),
    )
    for field_name, text in fields:
        text = own_words.sub(" ", text)
        lowered = text.lower()
        for word in BANNED_WORDS:
            if word in lowered:
                problems.append('%s mentions "%s"' % (field_name, word))
        if "spam" in lowered:
            if field_name == "subject line":
                problems.append('subject line uses the word "spam"')
            elif not may_say_spam:
                problems.append('%s says "spam" but SPF is not missing or broken' % field_name)
        for word in sorted(set(SCARE_RE.findall(lowered))):
            problems.append('%s uses the scare word "%s"' % (field_name, word))
        jargon = JARGON_RE.search(text)
        if jargon:
            problems.append('%s uses the tech word "%s"' % (field_name, jargon.group(0)))
        if "!" in text:
            problems.append("%s uses an exclamation mark" % field_name)
        if re.search(r"\d", text):
            problems.append("%s contains a number" % field_name)
        for sentence in re.split(r"(?<=[.?!])\s+", text):
            if len(sentence.split()) > MAX_SENTENCE_WORDS:
                problems.append("%s has a sentence over %d words" % (field_name, MAX_SENTENCE_WORDS))
    return problems
