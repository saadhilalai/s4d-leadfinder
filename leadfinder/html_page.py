"""Turning a web page's HTML into things the checks can read.

Uses Python's built-in HTML reader (no extra packages) and keeps:

* the visible text (not scripts, styles or hidden templates), with a
  line break between blocks such as paragraphs and headings;
* the page title and description;
* links (address and wording), forms and their fields, buttons;
* addresses of scripts and embedded frames, where chat widgets, booking
  tools and form builders show up;
* class and id names, by which some form builders can be recognised;
* email addresses hidden by Cloudflare's "email protection" (shown to
  every visitor, just scrambled in the page source).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Dict, List, Optional, Tuple
from urllib.parse import urldefrag, urljoin

BLOCK_TAGS = frozenset(
    (
        "address article aside blockquote br button dd details div dl dt fieldset figcaption figure"
        " footer form h1 h2 h3 h4 h5 h6 header hr label li main nav ol option p pre section summary"
        " table tbody td tfoot th thead tr ul"
    ).split()
)
HIDDEN_TAGS = frozenset("script style noscript template svg iframe object canvas".split())
VOID_TAGS = frozenset("area base br col embed hr img input link meta param source track wbr".split())
MAX_INLINE_SCRIPT = 300_000

_PUNCTUATION = {
    ord("’"): "'",
    ord("‘"): "'",
    ord("ʼ"): "'",
    ord("“"): '"',
    ord("”"): '"',
    ord("–"): "-",
    ord("—"): "-",
    ord("‒"): "-",
    ord("−"): "-",
    ord("‑"): "-",
    ord("­"): None,  # soft hyphen
    ord("​"): None,  # zero-width space
    ord("‌"): None,
    ord("‍"): None,
    ord("﻿"): None,
}
_SPACES_RE = re.compile(r"[ \t\r\f\v  -   　]+")


def clean_text(text: str) -> str:
    """Tidy text: plain quotes and dashes, single spaces, no blank lines."""
    text = unicodedata.normalize("NFKC", text).translate(_PUNCTUATION)
    lines = (_SPACES_RE.sub(" ", line).strip() for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


def decode_cloudflare_email(hex_string: str) -> str:
    """Unscramble a Cloudflare-protected address (first byte is the key)."""
    try:
        data = bytes.fromhex(hex_string.strip())
    except ValueError:
        return ""
    if len(data) < 2:
        return ""
    key = data[0]
    try:
        return bytes(byte ^ key for byte in data[1:]).decode("utf-8")
    except UnicodeDecodeError:
        return ""


@dataclass
class Link:
    url: str  # absolute address without #fragment (mailto:/tel: kept as written)
    text: str  # the link's wording (or its label)
    raw: str  # the href exactly as written


@dataclass
class FormField:
    tag: str  # input, textarea or select
    type: str  # text, email, tel, hidden, password, search...
    hint: str  # name, id, placeholder and labels, lower-cased


@dataclass
class Form:
    action: str
    hint: str  # role, class, id and label of the form, lower-cased
    fields: List[FormField] = field(default_factory=list)
    buttons: List[str] = field(default_factory=list)


@dataclass
class Page:
    """What was read from one web page."""

    url: str
    kind: str = "page"  # "homepage", "contact" or "about"
    title: str = ""
    description: str = ""
    text: str = ""
    links: List[Link] = field(default_factory=list)
    forms: List[Form] = field(default_factory=list)
    loose_fields: List[FormField] = field(default_factory=list)  # fields outside any <form>
    buttons: List[str] = field(default_factory=list)
    scripts: List[str] = field(default_factory=list)
    inline_script: str = ""
    frames: List[str] = field(default_factory=list)
    markers: str = ""  # class/id values, data-* attributes and custom element names
    protected_emails: List[str] = field(default_factory=list)

    @property
    def claim_text(self) -> str:
        """Visible text, title and description: what the business says."""
        return "\n".join(part for part in (self.text, self.title, self.description) if part)

    @property
    def embedded_urls(self) -> List[str]:
        return self.scripts + self.frames + [form.action for form in self.forms if form.action]


def _join(attributes: Dict[str, str], names: Tuple[str, ...]) -> str:
    return " ".join(attributes[name].strip() for name in names if attributes.get(name, "").strip())


class _PageReader(HTMLParser):
    def __init__(self, url: str):
        super().__init__(convert_charrefs=True)
        self.base = url
        self.page = Page(url=url)
        self._text: List[str] = []
        self._title: List[str] = []
        self._in_title = False
        self._hidden = 0
        self._code_tag = ""  # "script" or "style" while inside one
        self._inline: List[str] = []
        self._inline_size = 0
        self._link: Optional[Tuple[str, List[str], str]] = None
        self._form: Optional[Form] = None
        self._button: Optional[List[str]] = None
        self._markers: List[str] = []

    # -- helpers

    def _absolute(self, href: str) -> str:
        try:
            return urldefrag(urljoin(self.base, href))[0]
        except ValueError:
            return ""

    def _add_protected_email(self, hex_string: str) -> None:
        email = decode_cloudflare_email(hex_string)
        if email and email not in self.page.protected_emails:
            self.page.protected_emails.append(email)

    def _close_link(self) -> None:
        if self._link is None:
            return
        raw, parts, label = self._link
        self._link = None
        text = clean_text(" ".join(parts)).replace("\n", " ") or clean_text(label)
        lower = raw.lower()
        if lower.startswith(("mailto:", "tel:")):
            url = raw
        elif not raw or lower.startswith(("javascript:", "data:")):
            return
        else:
            url = self._absolute(raw)
        if url:
            self.page.links.append(Link(url=url, text=text, raw=raw))

    # -- HTMLParser callbacks

    def handle_starttag(self, tag: str, attrs) -> None:
        attributes: Dict[str, str] = {name.lower(): (value or "") for name, value in attrs}
        if "-" in tag:  # custom elements such as <chat-widget>
            self._markers.append(tag)
        for name in ("class", "id"):
            if attributes.get(name):
                self._markers.append(attributes[name])
        for name, value in attributes.items():
            if name.startswith("data-"):
                self._markers.append(name)
                if value and len(value) <= 60:
                    self._markers.append(value)
        if attributes.get("data-cfemail"):
            self._add_protected_email(attributes["data-cfemail"])

        if tag == "base" and attributes.get("href"):
            self.base = self._absolute(attributes["href"]) or self.base
        elif tag == "title":
            self._in_title = True
        elif tag == "meta":
            name = (attributes.get("name") or attributes.get("property") or "").lower()
            if name in ("description", "og:description") and not self.page.description:
                self.page.description = clean_text(attributes.get("content", ""))
        elif tag == "a":
            self._close_link()
            href = attributes.get("href", "").strip()
            if href.lower().startswith("/cdn-cgi/l/email-protection#"):
                self._add_protected_email(href.split("#", 1)[1])
            self._link = (href, [], attributes.get("aria-label") or attributes.get("title") or "")
        elif tag in ("script", "style"):
            self._code_tag = tag
            if tag == "script" and attributes.get("src"):
                self.page.scripts.append(self._absolute(attributes["src"]))
        elif tag in ("iframe", "frame", "embed"):
            src = attributes.get("src") or attributes.get("data-src") or ""
            if src:
                self.page.frames.append(self._absolute(src))
        elif tag == "form":
            action = attributes.get("action", "").strip()
            hint = _join(attributes, ("role", "class", "id", "name", "aria-label"))
            self._form = Form(action=self._absolute(action) if action else "", hint=hint.lower())
            self.page.forms.append(self._form)
        elif tag in ("input", "textarea", "select"):
            kind = attributes.get("type", "text" if tag == "input" else tag).strip().lower() or "text"
            hint = _join(attributes, ("name", "id", "placeholder", "aria-label", "autocomplete", "title"))
            form_field = FormField(tag=tag, type=kind, hint=hint.lower())
            (self._form.fields if self._form else self.page.loose_fields).append(form_field)
            if tag == "input" and kind in ("submit", "button") and attributes.get("value"):
                (self._form.buttons if self._form else self.page.buttons).append(attributes["value"])
        elif tag == "button":
            self._button = []
        elif tag == "img" and self._link is not None and attributes.get("alt"):
            self._link[1].append(" %s " % attributes["alt"])  # image buttons: "Read our reviews"

        if tag in HIDDEN_TAGS:
            self._hidden += 1
        if tag in BLOCK_TAGS:
            self._text.append("\n")

    def handle_startendtag(self, tag: str, attrs) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag == "a":
            self._close_link()
        elif tag == "form":
            self._form = None
        elif tag == "button" and self._button is not None:
            words = clean_text(" ".join(self._button)).replace("\n", " ")
            if words:
                (self._form.buttons if self._form else self.page.buttons).append(words)
            self._button = None
        elif tag == self._code_tag:
            self._code_tag = ""
        if tag in HIDDEN_TAGS and self._hidden:
            self._hidden -= 1
        if tag in BLOCK_TAGS:
            self._text.append("\n")

    def handle_data(self, data: str) -> None:
        if self._code_tag == "script":
            if self._inline_size < MAX_INLINE_SCRIPT:
                self._inline.append(data)
                self._inline_size += len(data)
            return
        if self._code_tag == "style":
            return
        if self._in_title:
            self._title.append(data)
            return
        if self._hidden:
            return
        self._text.append(data)
        if self._link is not None:
            self._link[1].append(data)
        if self._button is not None:
            self._button.append(data)

    def finish(self) -> Page:
        self._close_link()
        self.page.title = clean_text(" ".join(self._title)).replace("\n", " ")
        self.page.text = clean_text("".join(self._text))
        self.page.inline_script = "".join(self._inline)
        self.page.markers = " ".join(self._markers).lower()
        return self.page


def parse_page(html: str, url: str, kind: str = "page") -> Page:
    """Read one page of HTML. Never raises on messy HTML."""
    reader = _PageReader(url)
    try:
        reader.feed(html)
        reader.close()
    except Exception:  # very broken markup: keep whatever was read so far
        pass
    page = reader.finish()
    page.kind = kind
    return page
