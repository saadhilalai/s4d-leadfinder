"""What a business's homepage and contact page show.

Each check returns a Signal: True (seen), False (looked, not seen) or
None (couldn't tell). The detail says what was seen and where, in plain
words, so anyone can double-check it by opening the page.

The checks only read the pages; they never click, submit or follow
anything. Links to review sites are noted but never visited.
"""

from __future__ import annotations

import re
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import unquote, urlsplit

from .domains import host_matches
from .html_page import FormField, Page
from .models import Signal

WHERE = {"homepage": "the homepage", "contact": "the contact page", "about": "the about page"}
THIN_PAGE_CHARS = 80  # less visible text than this: the page needs JavaScript to show content


def where(page: Page) -> str:
    return WHERE.get(page.kind, "a page")


def is_thin(page: Page) -> bool:
    """True when a page shows almost no text without JavaScript."""
    return len(page.text) < THIN_PAGE_CHARS


def _snippet(text: str, start: int, end: int, width: int = 50) -> str:
    """The words around text[start:end] on the same line, cut at word boundaries."""
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    line_end = len(text) if line_end == -1 else line_end
    left = max(line_start, start - width)
    right = min(line_end, end + width)
    if left > line_start:  # cut inside the line: start at a whole word
        space = text.find(" ", left, start)
        left = space + 1 if space != -1 else left
    if right < line_end:  # cut inside the line: end at a whole word
        space = text.rfind(" ", end, right)
        right = space if space != -1 else right
    return " ".join(text[left:right].split())


def _clause(text: str, start: int, end: int) -> str:
    """The sentence (or line) that holds text[start:end]."""
    left = max(text.rfind(ch, 0, start) for ch in ".!?\n") + 1
    rights = [text.find(ch, end) for ch in ".!?\n"]
    rights = [r for r in rights if r != -1]
    right = min(rights) if rights else len(text)
    return text[left:right].strip()


# --------------------------------------------------------------------------
# Matching addresses of scripts, frames and links against known services
# --------------------------------------------------------------------------


def _split_pattern(pattern: str) -> Tuple[str, str]:
    host, _, path = pattern.partition("/")
    return host, ("/" + path) if path else ""


def url_matches(url: str, pattern: str) -> bool:
    """True when url is on pattern's host (or a subdomain) and holds its path."""
    host_part, path_part = _split_pattern(pattern)
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if not host or not host_matches(host, [host_part]):
        return False
    if not path_part:
        return True
    return path_part in (parts.path + ("?" + parts.query if parts.query else "")).lower()


def _first_service(urls: Iterable[str], services: Sequence[Tuple[str, str]]) -> str:
    for url in urls:
        for pattern, name in services:
            if url_matches(url, pattern):
                return name
    return ""


def _in_inline_script(script: str, services: Sequence[Tuple[str, str]]) -> str:
    if not script:
        return ""
    lowered = script.lower()
    for pattern, name in services:
        if re.search(r"(?<![a-z0-9-])" + re.escape(pattern), lowered):
            return name
    return ""


# --------------------------------------------------------------------------
# Phone number
# --------------------------------------------------------------------------

PHONE_TEXT_RE = re.compile(
    r"(?<![\w/.+\-])"
    r"(?:\+?1[\s.\-]?)?"
    r"(?:\(\s*([2-9]\d{2})\s*\)\s*|([2-9]\d{2})[\s.\-])"
    r"([2-9]\d{2})[\s.\-](\d{4})"
    r"(?![\w\-])"
)
_FAX_BEFORE_RE = re.compile(r"\bfax\b\W{0,4}$", re.IGNORECASE)


def format_phone(digits: str) -> str:
    return "(%s) %s-%s" % (digits[:3], digits[3:6], digits[6:])


def phone_from_tel_link(href: str) -> str:
    """'tel:+1-713-555-0123' -> '(713) 555-0123'; '' when not a US number."""
    number = unquote(href.split(":", 1)[1] if ":" in href else href)
    number = re.split(r"[;,]|ext|x", number, maxsplit=1, flags=re.IGNORECASE)[0]
    digits = re.sub(r"\D", "", number)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) == 10 and digits[0] in "23456789" and digits[3] in "23456789":
        return format_phone(digits)
    return ""


def phones_in_text(text: str) -> List[str]:
    """Phone numbers written on the page (fax numbers left out)."""
    found = []
    for match in PHONE_TEXT_RE.finditer(text):
        line_start = text.rfind("\n", 0, match.start()) + 1
        if _FAX_BEFORE_RE.search(text[line_start : match.start()][-16:]):
            continue
        area = match.group(1) or match.group(2)
        number = format_phone(area + match.group(3) + match.group(4))
        if number not in found:
            found.append(number)
    return found


def find_phone(pages: Sequence[Page]) -> Tuple[Signal, str]:
    """The business's phone number, preferring tap-to-call links."""
    for page in pages:
        for link in page.links:
            if link.url.lower().startswith("tel:") and not link.text.lower().startswith("fax"):
                number = phone_from_tel_link(link.url)
                if number:
                    return Signal(True, "tap-to-call link on %s" % where(page)), number
        numbers = phones_in_text(page.claim_text)
        if numbers:
            return Signal(True, "phone number shown on %s" % where(page)), numbers[0]
    if pages and all(is_thin(page) for page in pages):
        return Signal(None, "couldn't tell: the site needs JavaScript to show its content"), ""
    return Signal(False, "no phone number on %s" % _pages_phrase(pages)), ""


def _pages_phrase(pages: Sequence[Page]) -> str:
    return " or ".join(where(page) for page in pages) or "the website"


# --------------------------------------------------------------------------
# Contact form
# --------------------------------------------------------------------------

FORM_SERVICES = (
    ("jotform.com", "JotForm"),
    ("jotfor.ms", "JotForm"),
    ("typeform.com", "Typeform"),
    ("docs.google.com/forms", "Google Forms"),
    ("wufoo.com", "Wufoo"),
    ("formstack.com", "Formstack"),
    ("cognitoforms.com", "Cognito Forms"),
    ("hsforms.net", "HubSpot"),
    ("hsforms.com", "HubSpot"),
    ("123formbuilder.com", "123FormBuilder"),
    ("paperform.co", "Paperform"),
    ("forms.zohopublic.com", "Zoho Forms"),
    ("zfrmz.com", "Zoho Forms"),
    ("forms.office.com", "Microsoft Forms"),
    ("forms.microsoft.com", "Microsoft Forms"),
    ("formsite.com", "Formsite"),
    ("formspree.io", "Formspree"),
    ("getform.io", "Getform"),
    ("getjobber.com/work_request", "Jobber request form"),
    ("leadconnectorhq.com/widget/form", "LeadConnector"),
    ("leadconnectorhq.com/widget/survey", "LeadConnector"),
)

# Class names of form tools that draw their forms with JavaScript, so the
# <form> itself is missing from the page source. (Forms that are in the
# source are judged by their fields instead.)
FORM_MARKERS = (
    ("sqs-block-form", "Squarespace"),
    ("wsite-form", "Weebly"),
    ("dmform", "Duda"),
    ("nf-form-cont", "Ninja Forms"),
    ("hbspt-form", "HubSpot"),
)

_SKIP_FIELD_TYPES = ("hidden", "submit", "button", "image", "reset", "checkbox", "radio", "file")
_MESSAGE_WORDS = ("message", "comment", "details", "describe", "question", "help", "inquiry", "enquiry", "project")
_PHONE_WORDS = ("phone", "tel", "mobile", "cell")
_NEWSLETTER_RE = re.compile(r"newsletter|subscribe|mailchimp|mc-embedded|klaviyo|sign\s*up|join", re.IGNORECASE)


def classify_form(
    fields: Sequence[FormField], hint: str = "", action: str = "", buttons: Sequence[str] = ()
) -> str:
    """'contact', 'search', 'login', 'comment', 'newsletter' or 'other'."""
    hint = (hint + " " + action).lower()
    if any(field.type == "password" for field in fields):
        return "login"
    visible = [field for field in fields if field.type not in _SKIP_FIELD_TYPES]
    if "search" in hint or any(field.type == "search" for field in visible):
        return "search"
    if visible and all(field.hint.split()[:1] in (["s"], ["q"]) for field in visible):
        return "search"  # WordPress-style search box named "s" or "q"
    if "comment" in hint:
        return "comment"
    has_textarea = any(field.tag == "textarea" for field in visible)
    has_email = any(field.type == "email" or "mail" in field.hint for field in visible)
    has_phone = any(field.type == "tel" or any(w in field.hint for w in _PHONE_WORDS) for field in visible)
    has_name = any("name" in field.hint for field in visible)
    has_message = has_textarea or any(any(w in field.hint for w in _MESSAGE_WORDS) for field in visible)
    if has_message and (has_email or has_phone or has_name):
        return "contact"
    if _NEWSLETTER_RE.search(hint) or any(_NEWSLETTER_RE.search(label) for label in buttons):
        return "newsletter"
    if has_name and (has_email or has_phone):
        return "contact"  # "request a call back" and quote forms
    if has_email and len(visible) <= 2:
        return "newsletter"
    return "other"


def find_contact_form(pages: Sequence[Page]) -> Signal:
    for page in pages:
        for form in page.forms:
            if classify_form(form.fields, form.hint, form.action, form.buttons) == "contact":
                return Signal(True, "contact form on %s" % where(page))
        if page.loose_fields and classify_form(page.loose_fields, buttons=page.buttons) == "contact":
            return Signal(True, "contact form on %s" % where(page))
        service = _first_service(page.embedded_urls, FORM_SERVICES)
        if service:
            return Signal(True, "%s form on %s" % (service, where(page)))
        for marker, name in FORM_MARKERS:
            if marker in page.markers:
                return Signal(True, "%s form on %s" % (name, where(page)))
    if pages and all(is_thin(page) for page in pages):
        return Signal(None, "couldn't tell: the site needs JavaScript to show its content")
    return Signal(False, "no contact form on %s" % _pages_phrase(pages))


# --------------------------------------------------------------------------
# Online booking
# --------------------------------------------------------------------------

BOOKING_SERVICES = (
    ("housecallpro.com", "Housecall Pro"),
    ("getjobber.com/booking", "Jobber"),
    ("static.servicetitan.com/webscheduler", "ServiceTitan"),
    ("scheduler.servicetitan.com", "ServiceTitan"),
    ("scheduleengine.net", "ServiceTitan"),
    ("calendly.com", "Calendly"),
    ("acuityscheduling.com", "Acuity Scheduling"),
    ("squareup.com/appointments", "Square Appointments"),
    ("book.squareup.com", "Square Appointments"),
    ("setmore.com", "Setmore"),
    ("simplybook.me", "SimplyBook.me"),
    ("booksy.com", "Booksy"),
    ("vagaro.com", "Vagaro"),
    ("schedulicity.com", "Schedulicity"),
    ("youcanbook.me", "YouCanBookMe"),
    ("10to8.com", "10to8"),
    ("appointy.com", "Appointy"),
    ("tidycal.com", "TidyCal"),
    ("bookingkoala.com", "BookingKoala"),
    ("launch27.com", "Launch27"),
    ("maidcentral.com", "MaidCentral"),
    ("book.servicem8.com", "ServiceM8"),
    ("workiz.com", "Workiz"),
    ("fieldedge.com", "FieldEdge"),
    ("kickserv.com", "Kickserv"),
    ("serviceautopilot.com", "Service Autopilot"),
    ("fieldroutes.com", "FieldRoutes"),
    ("gorilladesk.com", "GorillaDesk"),
    ("zenbooker.com", "Zenbooker"),
    ("mindbodyonline.com", "Mindbody"),
    ("fresha.com", "Fresha"),
    ("styleseat.com", "StyleSeat"),
    ("glossgenius.com", "GlossGenius"),
    ("meetings.hubspot.com", "HubSpot Meetings"),
    ("calendar.app.google", "Google Calendar"),
    ("calendar.google.com/calendar/appointments", "Google Calendar"),
    ("outlook.office365.com/owa/calendar", "Microsoft Bookings"),
    ("bookings.cloud.microsoft", "Microsoft Bookings"),
    ("leadconnectorhq.com/widget/booking", "LeadConnector"),
    ("bookeo.com", "Bookeo"),
    ("timetap.com", "TimeTap"),
    ("schedulista.com", "Schedulista"),
    ("xtime.com", "Xtime"),
    ("shopmonkey.io", "Shopmonkey"),
)

_BOOKING_BUTTON_RE = re.compile(
    r"\b(?:book|schedule)\s+(?:it\s+|your\s+)?(?:online|now|today)\b"
    r"|\bonline\s+(?:booking|scheduling)\b"
    r"|\b(?:book|schedule)\s+(?:an?\s+|your\s+)?(?:appointment|service|visit|cleaning|job)\b",
    re.IGNORECASE,
)
_BOOKING_TEXT_RE = re.compile(
    r"\b(?:book|schedule)\s+(?:(?:an?|your)\s+(?:appointment|service|visit|cleaning)\s+)?online\b"
    r"|\bonline\s+(?:booking|scheduling)\b",
    re.IGNORECASE,
)


def find_online_booking(pages: Sequence[Page]) -> Signal:
    for page in pages:
        link_urls = [link.url for link in page.links]
        service = _first_service(page.embedded_urls + link_urls, BOOKING_SERVICES)
        if service:
            return Signal(True, "%s booking on %s" % (service, where(page)))
    for page in pages:
        for link in page.links:
            if link.url.lower().startswith(("tel:", "mailto:", "sms:")):
                continue
            if _BOOKING_BUTTON_RE.search(link.text):
                return Signal(True, '"%s" button on %s' % (link.text.strip(), where(page)))
        for label in page.buttons + [b for form in page.forms for b in form.buttons]:
            if _BOOKING_BUTTON_RE.search(label):
                return Signal(True, '"%s" button on %s' % (label.strip(), where(page)))
        match = _BOOKING_TEXT_RE.search(page.claim_text)
        if match:
            return Signal(True, 'says "%s" on %s' % (_snippet(page.claim_text, match.start(), match.end(), 25), where(page)))
    if pages and all(is_thin(page) for page in pages):
        return Signal(None, "couldn't tell: the site needs JavaScript to show its content")
    return Signal(False, "no online booking on %s" % _pages_phrase(pages))


# --------------------------------------------------------------------------
# Chat widget
# --------------------------------------------------------------------------

CHAT_SERVICES = (
    ("widget.intercom.io", "Intercom"),
    ("js.intercomcdn.com", "Intercom"),
    ("js.driftt.com", "Drift"),
    ("js.drift.com", "Drift"),
    ("cdn.livechatinc.com", "LiveChat"),
    ("embed.tawk.to", "Tawk.to"),
    ("code.tidio.co", "Tidio"),
    ("static.zdassets.com", "Zendesk"),
    ("v2.zopim.com", "Zendesk"),
    ("js.usemessages.com", "HubSpot chat"),
    ("client.crisp.chat", "Crisp"),
    ("static.olark.com", "Olark"),
    ("wchat.freshchat.com", "Freshchat"),
    ("connect.podium.com", "Podium"),
    ("widgets.leadconnectorhq.com", "LeadConnector"),
    ("salesiq.zoho.com", "Zoho SalesIQ"),
    ("salesiq.zohopublic.com", "Zoho SalesIQ"),
    ("smartsuppchat.com", "Smartsupp"),
    ("code.jivosite.com", "JivoChat"),
    ("lpcdn.lpsnmedia.net", "LivePerson"),
    ("call.chatra.io", "Chatra"),
    ("comm100.com", "Comm100"),
    ("snapengage.com", "SnapEngage"),
    ("formilla.com", "Formilla"),
    ("apexchat.net", "ApexChat"),
    ("apexchat.com", "ApexChat"),
    ("smith.ai", "Smith.ai"),
    ("beacon-v2.helpscout.net", "Help Scout"),
    ("chat.broadly.com", "Broadly"),
    ("kenect.com", "Kenect"),
    ("landbot.io", "Landbot"),
    ("chatbase.co", "Chatbase"),
)


def find_chat_widget(pages: Sequence[Page]) -> Signal:
    for page in pages:
        service = _first_service(page.scripts + page.frames, CHAT_SERVICES) or _in_inline_script(
            page.inline_script, CHAT_SERVICES
        )
        if service:
            return Signal(True, "%s chat on %s" % (service, where(page)))
    if pages and all(is_thin(page) for page in pages):
        return Signal(None, "couldn't tell: the site needs JavaScript to show its content")
    return Signal(False, "no chat widget on %s" % _pages_phrase(pages))


# --------------------------------------------------------------------------
# What the business says: 24/7, after hours, emergencies, answering
# --------------------------------------------------------------------------

ALWAYS_OPEN_RE = re.compile(
    r"(?<![\d./])24\s?(?:/|-|x)\s?7(?![\d])"
    r"|\b24\s?(?:hours?|hrs?)\s+(?:a|per)\s+day\b(?:,?\s+7\s+days\b)?"
    r"|\b24\s?(?:hours?|hrs?),?\s+7\s+days\b"
    r"|\b24[\s-]?(?:hour|hr)\s+(?:emergency|emergencies|service|services|availability|repairs?|"
    r"dispatch|support|plumb\w*|electric\w*|hvac|ac|a/c|heating|cooling|towing|lockout|locksmith\w*|"
    r"roof\w*|water|restoration|answering|live)\b"
    r"|\b(?:open|available|here|on call)\s+24\s?(?:hours?|hrs?)\b(?:,?\s+(?:a\s+day,?\s+)?7\s+days\b)?"
    r"|\b(?:a)?round[\s-]the[\s-]clock\b"
    r"|\bday\s+or\s+night\b"  # not "Day & Night": that's an HVAC brand
    r"|\bafter[\s-]?hours\b"
    r"|\b(?:nights?|evenings?)\s*(?:,|and|&)\s*weekends?\b"
    r"|\bweekends?\s*(?:,|and|&)\s*holidays\b"
    r"|\bwe\s+never\s+close\b",
    re.IGNORECASE,
)
_ONLINE_ONLY_RE = re.compile(r"\b(?:online|pay|payment|portal|bill|account)\b", re.IGNORECASE)
_PHONE_CONTEXT_RE = re.compile(r"\b(?:emergenc\w*|call|phone|answer\w*|technicians?|techs?|dispatch\w*)\b", re.IGNORECASE)

_EMERGENCY_RE = re.compile(r"\bemergenc(?:y|ies)\b", re.IGNORECASE)
_NOT_EMERGENCY_RE = re.compile(r"\bnon[\s-]?emergenc|\bnot\s+an?\s+emergenc|\b911\b", re.IGNORECASE)

_ANSWERING_RE = re.compile(
    r"\banswering\s+service\b|\b(?:virtual|live|ai)\s+receptionists?\b|\blive\s+answering\b"
    r"|\blive\s+operators?\b|\b(?:real|live)\s+(?:person|human)\b|\bcall\s+cent(?:er|re)\b",
    re.IGNORECASE,
)


def _claim(
    pages: Sequence[Page],
    pattern: "re.Pattern[str]",
    keep: Callable[[str], bool] = lambda clause: True,
) -> Optional[Tuple[Page, str]]:
    for page in pages:
        text = page.claim_text
        for match in pattern.finditer(text):
            if keep(_clause(text, match.start(), match.end())):
                return page, _snippet(text, match.start(), match.end())
    return None


def _is_phone_availability(clause: str) -> bool:
    """Leave out "pay your bill online 24/7" and "book online 24/7"."""
    return not _ONLINE_ONLY_RE.search(clause) or bool(_PHONE_CONTEXT_RE.search(clause))


def _claim_signal(pages: Sequence[Page], found: Optional[Tuple[Page, str]], what: str) -> Signal:
    if found:
        page, snippet = found
        return Signal(True, 'says "%s" on %s' % (snippet, where(page)), quote=snippet)
    if pages and all(is_thin(page) for page in pages):
        return Signal(None, "couldn't tell: the site needs JavaScript to show its content")
    return Signal(False, "no %s on %s" % (what, _pages_phrase(pages)))


def always_open_words(text: str) -> str:
    """The words of a 24/7 or after-hours claim in a quote ('' if none)."""
    match = ALWAYS_OPEN_RE.search(text or "")
    return match.group(0) if match else ""


def find_after_hours(pages: Sequence[Page]) -> Signal:
    return _claim_signal(pages, _claim(pages, ALWAYS_OPEN_RE, _is_phone_availability), "24/7 or after-hours claim")


def find_emergency_service(pages: Sequence[Page]) -> Signal:
    found = _claim(pages, _EMERGENCY_RE, lambda clause: not _NOT_EMERGENCY_RE.search(clause))
    return _claim_signal(pages, found, "mention of emergency service")


def find_answering_service(pages: Sequence[Page]) -> Signal:
    return _claim_signal(pages, _claim(pages, _ANSWERING_RE), "mention of live answering")


# --------------------------------------------------------------------------
# Reviews
# --------------------------------------------------------------------------

REVIEW_WIDGETS = (
    ("trustindex.io", "Trustindex"),
    ("embedsocial.com", "EmbedSocial"),
    ("widget.trustpilot.com", "Trustpilot"),
    ("nicejob.co", "NiceJob"),
    ("nicejob.com", "NiceJob"),
    ("grade.us", "Grade.us"),
    ("gatherup.com", "GatherUp"),
    ("featurable.com", "Featurable"),
    ("reviewsonmywebsite.com", "Reviews on my Website"),
    ("sociablekit.com/google-reviews", "SociableKit"),
    ("birdeye.com", "Birdeye"),
)
_REVIEW_WORDS_RE = re.compile(r"\breviews?\b|\btestimonials?\b|\brate\s+us\b|\bstar\s+ratings?\b", re.IGNORECASE)
_REVIEW_SITES = (
    ("yelp.com", "Yelp"),
    ("bbb.org", "BBB"),
    ("angi.com", "Angi"),
    ("angieslist.com", "Angi"),
    ("homeadvisor.com", "HomeAdvisor"),
    ("thumbtack.com", "Thumbtack"),
    ("nextdoor.com", "Nextdoor"),
    ("houzz.com", "Houzz"),
    ("trustpilot.com", "Trustpilot"),
    ("birdeye.com", "Birdeye"),
    ("porch.com", "Porch"),
    ("expertise.com", "Expertise.com"),
)
_GOOGLE_HOSTS = ("google.com", "g.page", "goo.gl", "g.co", "maps.app.goo.gl")


def _is_google_host(host: str) -> bool:
    return host_matches(host, _GOOGLE_HOSTS) or bool(re.match(r"^(?:[\w-]+\.)*google\.[a-z.]+$", host))


def review_link_kind(url: str, text: str, own_scope_check: Callable[[str], bool], raw: str = "") -> str:
    """Name of the reviews a link points to ('' when it's not a reviews link)."""
    lowered = url.lower()
    raw = (raw or url).lower()
    if not lowered.startswith(("http://", "https://")):
        return ""
    host = (urlsplit(lowered).hostname or "").lower()
    path = urlsplit(lowered).path
    says_reviews = bool(_REVIEW_WORDS_RE.search(text))
    if _is_google_host(host):
        if "writereview" in lowered or "review" in path or "lrd=" in raw or says_reviews:
            return "Google reviews"
        return ""  # a plain map or directions link
    if host_matches(host, ["facebook.com", "fb.com"]):
        return "Facebook reviews" if ("review" in path or says_reviews) else ""
    for domain, name in _REVIEW_SITES:
        if host_matches(host, [domain]):
            if domain == "yelp.com" and not path.startswith("/biz/"):
                return ""
            return name
    if own_scope_check(url):
        if says_reviews or "review" in path or "testimonial" in path:
            return 'a "Reviews" page on their site'
        return ""
    return "reviews" if says_reviews else ""


def find_reviews_link(pages: Sequence[Page], own_scope_check: Callable[[str], bool]) -> Signal:
    for page in pages:
        for link in page.links:
            kind = review_link_kind(link.url, link.text, own_scope_check, link.raw)
            if kind:
                return Signal(True, "link to %s on %s" % (kind, where(page)))
        service = _first_service(page.scripts + page.frames, REVIEW_WIDGETS)
        if service:
            return Signal(True, "shows reviews (%s) on %s" % (service, where(page)))
    if pages and all(is_thin(page) for page in pages):
        return Signal(None, "couldn't tell: the site needs JavaScript to show its content")
    return Signal(False, "no link to reviews on %s" % _pages_phrase(pages))


# --------------------------------------------------------------------------
# Everything at once
# --------------------------------------------------------------------------


def detect_signals(pages: Sequence[Page], own_scope_check: Callable[[str], bool]) -> Dict[str, object]:
    """Run every website check on the homepage and contact page."""
    phone_signal, phone = find_phone(pages)
    return {
        "phone_shown": phone_signal,
        "phone": phone,
        "contact_form": find_contact_form(pages),
        "online_booking": find_online_booking(pages),
        "chat_widget": find_chat_widget(pages),
        "answering_service": find_answering_service(pages),
        "after_hours": find_after_hours(pages),
        "emergency_service": find_emergency_service(pages),
        "reviews_link": find_reviews_link(pages, own_scope_check),
    }

