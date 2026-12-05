"""Runs the four email checks (MX, SPF, DMARC, DKIM) for one domain.

Only public DNS records are read. No email is ever sent, and no mail
server is ever contacted.
"""

from __future__ import annotations

from typing import Iterable

from .dkim import DEFAULT_SELECTORS, check_dkim
from .dmarc import check_dmarc
from .dns_client import Resolver
from .models import EmailCheck
from .mx import check_mx
from .spf import check_spf


def check_email(domain: str, resolver: Resolver, dkim_selectors: Iterable[str] = DEFAULT_SELECTORS) -> EmailCheck:
    result = EmailCheck(domain=domain)
    result.mx = check_mx(domain, resolver)
    if result.mx.status == "domain_not_found":
        result.status = "domain_not_found"
        result.notes.append(
            "%s does not exist in DNS - check the website address in your sheet." % domain
        )
        return result

    result.spf = check_spf(domain, resolver)
    result.dmarc = check_dmarc(domain, resolver)
    result.dkim = check_dkim(domain, resolver, dkim_selectors)

    failed = [
        name
        for name, status in (
            ("mail server", result.mx.status),
            ("approved senders list", result.spf.status),
            ("fake-email protection", result.dmarc.status),
        )
        if status == "error"
    ]
    if len(failed) == 3:
        result.status = "lookup_failed"
        result.notes.append("DNS lookups failed for %s; try this one again later." % domain)
    elif failed:
        result.notes.append("Couldn't check the %s for %s." % (" or ".join(failed), domain))
    return result


def skipped_email_check(kind: str, reason: str, domain: str = "") -> EmailCheck:
    """An email check that was not run (no domain of their own, etc.)."""
    return EmailCheck(domain=domain, status="skipped", skip_kind=kind, skipped_reason=reason)
