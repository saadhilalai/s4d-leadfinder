"""Email signature (DKIM) check.

DKIM keys live at "<selector>._domainkey.<domain>", and the selector name
is chosen by the email provider, so it can't be listed. The tool tries
common selector names. A key only counts as found when its "p=" tag holds
a real public key; an empty "p=" means the key was switched off.

Not finding a key is never treated as a problem: it is reported as "not
confirmed", because the business may use a selector name we didn't try.
"""

from __future__ import annotations

import base64
import binascii
import re
from typing import Iterable

from .dns_client import Resolver
from .models import DNS_ERROR, DNS_OK, DkimResult
from .taglist import first_values, parse_tag_list

DEFAULT_SELECTORS = ("google", "selector1", "selector2", "default", "k1", "s1", "s2", "mail", "dkim")

MIN_RSA_KEY_BYTES = 64  # far smaller than any real RSA key (a 512-bit key is ~94 bytes)
ED25519_KEY_BYTES = 32

KEY_REAL = "real"
KEY_EMPTY = "empty"
KEY_NONE = "none"


def key_state(text: str) -> str:
    """Say whether a TXT record holds a real DKIM public key.

    Returns "real", "empty" (p= is blank: key switched off) or "none"
    (not a DKIM key record, or the key is not a usable key).
    """
    values = first_values(parse_tag_list(text))
    version = values.get("v")
    if version is not None and version.strip().upper() != "DKIM1":
        return KEY_NONE
    if "p" not in values:
        return KEY_NONE
    key = re.sub(r"\s+", "", values["p"])
    if not key:
        return KEY_EMPTY
    key += "=" * (-len(key) % 4)
    try:
        raw = base64.b64decode(key, validate=True)
    except (binascii.Error, ValueError):
        return KEY_NONE
    key_type = re.sub(r"\s+", "", values.get("k", "")).lower() or "rsa"
    if key_type == "ed25519":
        return KEY_REAL if len(raw) == ED25519_KEY_BYTES else KEY_NONE
    # RSA keys are DER-encoded: they start with a SEQUENCE byte (0x30).
    if len(raw) >= MIN_RSA_KEY_BYTES and raw[0] == 0x30:
        return KEY_REAL
    return KEY_NONE


def check_dkim(domain: str, resolver: Resolver, selectors: Iterable[str] = DEFAULT_SELECTORS) -> DkimResult:
    selectors = list(selectors)
    found, empty, failed = [], [], []
    for selector in selectors:
        answer = resolver.lookup("%s._domainkey.%s" % (selector, domain), "TXT")
        if answer.status == DNS_ERROR:
            failed.append(selector)
            continue
        if answer.status != DNS_OK:
            continue
        states = [key_state(text) for text in answer.records]
        if KEY_REAL in states:
            found.append(selector)
        elif KEY_EMPTY in states:
            empty.append(selector)

    if found:
        return DkimResult("found", selectors=found, detail="Found (selector: %s)." % ", ".join(found))
    detail = "Not confirmed (tried %d common names; this is not a problem by itself)." % len(selectors)
    if empty:
        detail += " Empty key (switched off) at: %s." % ", ".join(empty)
    if failed:
        detail += " Some lookups failed."
    return DkimResult("not_confirmed", detail=detail)
