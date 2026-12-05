"""Reading "tag=value; tag=value" records (used by DMARC and DKIM)."""

from __future__ import annotations

from typing import Dict, List, Tuple


def parse_tag_list(record: str) -> List[Tuple[str, str]]:
    """Split "v=DMARC1; p=none" into [("v", "DMARC1"), ("p", "none")].

    Tag names are lower-cased; values keep their case. A part without
    "=" becomes (part, "").
    """
    tags = []
    for part in record.split(";"):
        part = part.strip()
        if not part:
            continue
        key, sep, value = part.partition("=")
        tags.append((key.strip().lower(), value.strip() if sep else ""))
    return tags


def first_values(tags: List[Tuple[str, str]]) -> Dict[str, str]:
    """Tag -> value, keeping the first value when a tag repeats."""
    values: Dict[str, str] = {}
    for key, value in tags:
        values.setdefault(key, value)
    return values
