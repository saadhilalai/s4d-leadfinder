"""Plain data containers shared by the whole tool.

Every check stores what it found in one of these small classes, so the
code that writes the CSV, the summary and the first lines never has to
redo any work or talk to the network.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# --------------------------------------------------------------------------
# Input
# --------------------------------------------------------------------------


@dataclass
class Business:
    """One row of the input CSV."""

    row_number: int  # line in the input file (the header is line 1)
    name: str
    website: str
    niche: str = ""
    city: str = ""
    # Every column of the input row, so tracker columns can be copied
    # straight through to the output.
    original: Dict[str, str] = field(default_factory=dict)


# --------------------------------------------------------------------------
# DNS
# --------------------------------------------------------------------------

DNS_OK = "ok"  # the name exists and has records of the type asked for
DNS_NXDOMAIN = "nxdomain"  # the name does not exist at all
DNS_NOANSWER = "noanswer"  # the name exists but has no records of that type
DNS_ERROR = "error"  # the lookup failed (timeout, server failure...)


@dataclass(frozen=True)
class DnsAnswer:
    """The answer to one DNS question, such as "TXT records for x.com".

    ``records`` holds strings for TXT records (each record's pieces
    already joined together) and ``(preference, host)`` pairs for MX
    records.
    """

    status: str
    records: Tuple = ()
    error: str = ""

    @property
    def failed(self) -> bool:
        return self.status == DNS_ERROR


# --------------------------------------------------------------------------
# Email checks
# --------------------------------------------------------------------------


@dataclass
class MxResult:
    """Mail server (MX) check.

    status: "found", "none", "null_mx" (the domain says it takes no
    email), "domain_not_found" or "error".
    """

    status: str
    hosts: List[str] = field(default_factory=list)
    provider: str = ""
    detail: str = ""

    @property
    def has_mail_server(self) -> Optional[bool]:
        if self.status == "found":
            return True
        if self.status in ("none", "null_mx"):
            return False
        return None


@dataclass
class SpfResult:
    """Approved senders list (SPF) check.

    status: "ok", "missing", "broken" or "error" (lookup failed).
    problem_kind says why a record is broken: "typo", "syntax",
    "multiple", "malformed", "too_many_lookups", "include_missing",
    "include_broken" or "loop".
    """

    status: str
    record: str = ""
    problems: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    problem_kind: str = ""
    lookups: Optional[int] = None
    allows_anyone: bool = False  # ends in "+all": every server is approved


@dataclass
class DmarcResult:
    """Fake-email protection (DMARC) check.

    status: "none", "watching" (p=none or pct=0), "on" (quarantine or
    reject) or "error" (lookup failed).
    """

    status: str
    record: str = ""
    policy: str = ""
    pct: Optional[int] = None
    detail: str = ""
    warnings: List[str] = field(default_factory=list)


@dataclass
class DkimResult:
    """Email signature (DKIM) check.

    status: "found" or "not_confirmed". Not finding a signature is never
    treated as a problem: the tool can only try common selector names.
    """

    status: str
    selectors: List[str] = field(default_factory=list)
    detail: str = ""


@dataclass
class EmailCheck:
    """All email checks for one domain.

    status: "checked", "skipped" (no domain of their own to check),
    "domain_not_found" or "lookup_failed".
    skip_kind (when skipped): "no_website", "directory", "no_own_domain"
    or "not_requested".
    """

    domain: str = ""
    status: str = "checked"
    skip_kind: str = ""
    skipped_reason: str = ""
    mx: Optional[MxResult] = None
    spf: Optional[SpfResult] = None
    dmarc: Optional[DmarcResult] = None
    dkim: Optional[DkimResult] = None
    notes: List[str] = field(default_factory=list)


# --------------------------------------------------------------------------
# Website checks
# --------------------------------------------------------------------------


@dataclass
class Signal:
    """A yes/no finding from the website, with a short explanation.

    value is True (yes), False (no) or None (unknown: the page could
    not be checked).
    """

    value: Optional[bool] = None
    detail: str = ""
    quote: str = ""  # the business's own words, for claims such as "24/7 service"


@dataclass
class PageVisit:
    """One page the tool tried to read."""

    kind: str  # "homepage", "contact" or "about"
    url: str
    outcome: str  # "ok", "robots_blocked", "http_error", "network_error"...
    detail: str = ""


@dataclass
class WebsiteCheck:
    """Everything learned from the business's own website.

    status: "ok", "not_checked", "no_website", "directory" (a directory
    or social media link was given; never visited), "directory_redirect"
    (the site sent us to a directory; not followed), "robots_blocked",
    "unreachable", "http_error", "not_html" or "error".
    """

    status: str = "not_checked"
    start_url: str = ""
    final_url: str = ""
    platform: str = ""  # website builder name when on a shared address
    pages: List[PageVisit] = field(default_factory=list)
    phone_shown: Signal = field(default_factory=Signal)
    phone: str = ""
    contact_form: Signal = field(default_factory=Signal)
    online_booking: Signal = field(default_factory=Signal)
    chat_widget: Signal = field(default_factory=Signal)
    answering_service: Signal = field(default_factory=Signal)
    after_hours: Signal = field(default_factory=Signal)
    emergency_service: Signal = field(default_factory=Signal)
    reviews_link: Signal = field(default_factory=Signal)
    public_email: str = ""
    public_email_url: str = ""  # the page it was published on
    other_emails: List[str] = field(default_factory=list)
    owner_first_name: str = ""
    owner_evidence: str = ""
    notes: List[str] = field(default_factory=list)

    @property
    def loaded(self) -> bool:
        return self.status == "ok"


# --------------------------------------------------------------------------
# Scoring and outreach
# --------------------------------------------------------------------------


@dataclass
class Fit:
    """How good a lead is for one offer.

    score is 0-100 (None when unknown); label is "High", "Medium",
    "Low", "Not a fit" or "Unknown"; reason is plain English.
    """

    score: Optional[int]
    label: str
    reason: str


@dataclass
class Outreach:
    """Personal opening text for one lead. Nothing is ever sent."""

    angle: str  # "email_fix", "never_miss" or "general"
    greeting: str
    first_line: str
    first_line_email_fix: str
    first_line_never_miss: str
    subject_line: str


@dataclass
class Lead:
    """One finished output row."""

    business: Business
    website: WebsiteCheck
    email: EmailCheck
    email_fix: Fit
    never_miss: Fit
    outreach: Outreach
    checked_at: str
    notes: List[str] = field(default_factory=list)
