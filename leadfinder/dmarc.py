"""Fake-email protection (DMARC) check, following RFC 7489.

DMARC tells inboxes what to do with email that pretends to come from a
domain. The check reports one of:

* none     - no usable record: anyone can send email that looks like it
             came from the domain (also when the record is malformed or
             there are two records, because inboxes then ignore it);
* watching - "p=none", or "pct=0": fakes are reported but still
             delivered;
* on       - "p=quarantine" or "p=reject" with pct above 0;
* error    - the lookup itself failed.
"""

from __future__ import annotations

import re
from typing import Optional, Tuple

from .dns_client import Resolver
from .models import DNS_ERROR, DNS_OK, DmarcResult
from .taglist import first_values, parse_tag_list

POLICIES = ("none", "quarantine", "reject")


def _looks_like_dmarc(text: str) -> bool:
    return re.sub(r"\s+", "", text).lower().startswith("v=dmarc")


def _parse_pct(raw: Optional[str]) -> Tuple[int, str]:
    if raw is None:
        return 100, ""
    raw = raw.strip()
    if re.fullmatch(r"[0-9]{1,3}", raw) and int(raw) <= 100:
        return int(raw), ""
    return 100, "pct=%s is not valid (it must be 0 to 100), so inboxes use 100." % raw


def _has_report_address(rua: str) -> bool:
    for uri in rua.split(","):
        uri = uri.strip().lower()
        if uri.startswith("mailto:") and "@" in uri:
            return True
    return False


def evaluate_dmarc(record: str) -> DmarcResult:
    """Classify one DMARC record."""
    record = record.strip()
    tags = parse_tag_list(record)
    warnings = []

    if not tags or tags[0][0] != "v":
        return DmarcResult(
            "none",
            record=record,
            detail="The record has an error ('v=DMARC1' must come first), so inboxes ignore it.",
        )
    version = tags[0][1]
    if version != "DMARC1":
        if re.match(r"dmarc1\s", version, re.IGNORECASE):
            return DmarcResult(
                "none",
                record=record,
                detail="The record has a formatting error (';' missing after v=DMARC1), "
                "so inboxes ignore it.",
            )
        if version.upper() != "DMARC1":
            return DmarcResult(
                "none",
                record=record,
                detail="The record has an error (v=%s), so inboxes ignore it." % version,
            )
        warnings.append("'DMARC1' should be written in capital letters.")

    values = first_values(tags[1:])
    pct, pct_warning = _parse_pct(values.get("pct"))
    if pct_warning:
        warnings.append(pct_warning)
    policy = values.get("p", "").strip().lower()

    if policy not in POLICIES:
        what = "missing" if "p" not in values else "not valid (p=%s)" % values["p"]
        if _has_report_address(values.get("rua", "")):
            # RFC 7489 6.6.3: act as if p=none when reports are requested.
            return DmarcResult(
                "watching",
                record=record,
                pct=pct,
                detail="The policy is %s; inboxes treat it as watching only." % what,
                warnings=warnings,
            )
        return DmarcResult(
            "none",
            record=record,
            pct=pct,
            detail="The policy is %s, so inboxes ignore the record." % what,
            warnings=warnings,
        )

    if policy == "none":
        return DmarcResult(
            "watching",
            record=record,
            policy=policy,
            pct=pct,
            detail="p=none: fakes are reported but still delivered.",
            warnings=warnings,
        )
    if pct == 0:
        return DmarcResult(
            "watching",
            record=record,
            policy=policy,
            pct=pct,
            detail="p=%s but pct=0, so no fake email is actually stopped." % policy,
            warnings=warnings,
        )
    action = "sent to junk" if policy == "quarantine" else "blocked"
    detail = "p=%s: fake emails are %s" % (policy, action)
    if pct < 100:
        detail += " (for %d%% of messages)" % pct
    return DmarcResult(
        "on", record=record, policy=policy, pct=pct, detail=detail + ".", warnings=warnings
    )


def check_dmarc(domain: str, resolver: Resolver) -> DmarcResult:
    answer = resolver.lookup("_dmarc." + domain, "TXT")
    if answer.status == DNS_ERROR:
        return DmarcResult("error", detail="Couldn't look up the DMARC record: %s" % answer.error)
    texts = list(answer.records) if answer.status == DNS_OK else []
    candidates = [text for text in texts if _looks_like_dmarc(text)]
    if not candidates:
        return DmarcResult("none", detail="No DMARC record found.")
    if len(candidates) > 1:
        return DmarcResult(
            "none",
            record=" | ".join(candidates),
            detail="There are %d DMARC records, so inboxes ignore them all." % len(candidates),
        )
    return evaluate_dmarc(candidates[0])
