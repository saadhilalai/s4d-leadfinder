"""Reading the businesses CSV.

The CSV can come straight from the Google Sheet tracker (File > Download
> Comma-separated values) or from a research list. The tool needs a
business name and a website column; niche and city are optional. It
finds them from the header row ("Business Name", "Company", "Website",
"URL", "Niche", "Category", "City"...), or from [input] in
leadfinder.toml. Every other column is kept, so it can be copied to the
results.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence, Tuple, Union

from .models import Business

FIELD_NAMES = ("name", "website", "niche", "city")
REQUIRED = ("name", "website")

# Header titles the tool recognises, best first (compared without case,
# spaces or punctuation: "Business_Name" is "business name").
HEADER_ALIASES: Dict[str, Tuple[str, ...]] = {
    "name": ("business name", "name", "business", "company name", "company", "business title",
             "account name", "lead name", "name of business"),
    "website": ("website", "website url", "web site", "site", "url", "web address", "homepage", "home page",
                "domain", "web"),
    "niche": ("niche", "category", "industry", "trade", "business type", "type", "business category",
              "service", "services", "vertical"),
    "city": ("city", "town", "city town", "market", "metro"),
}
# Second try: a header that contains one of these words (but none of the "not" words).
HEADER_WORDS: Dict[str, Tuple[Tuple[str, ...], Tuple[str, ...]]] = {
    "name": (("business", "company"), ("owner", "contact", "email", "phone", "website", "url", "type", "category")),
    "website": (("website", "url", "site", "domain"), ("email", "facebook", "yelp", "google", "maps")),
    "niche": (("niche", "category", "industry", "trade"), ()),
    "city": (("city",), ()),
}
INVISIBLE = "﻿​‌‍⁠"


class InputError(ValueError):
    """A problem with the input CSV, explained in plain words."""


@dataclass
class InputFile:
    path: Path
    businesses: List[Business]
    headers: List[str]
    columns: Dict[str, str]  # "name"/"website"/"niche"/"city" -> header ("" when there is none)
    encoding: str = "utf-8"
    delimiter: str = ","
    blank_rows: int = 0
    skipped_rows: List[int] = field(default_factory=list)  # rows with neither a name nor a website
    notes: List[str] = field(default_factory=list)

    @property
    def used_headers(self) -> List[str]:
        return [header for header in self.columns.values() if header]


def header_key(text: str) -> str:
    """'Business_Name ' -> 'business name'."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split())


def column_letter(index: int) -> str:
    """0 -> 'A', 25 -> 'Z', 26 -> 'AA', as in a spreadsheet."""
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


def clean_cell(value: str) -> str:
    return (value or "").strip().strip(INVISIBLE).strip()


def decode(raw: bytes) -> Tuple[str, str]:
    """Text and encoding name. Google Sheets saves UTF-8; older Excel files may not."""
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1"), "latin-1"


def guess_delimiter(text: str) -> str:
    """Comma, semicolon or tab: whichever the header line uses most."""
    for line in text.splitlines():
        if line.strip():
            counts = {delimiter: line.count(delimiter) for delimiter in (",", ";", "\t")}
            best = max(counts, key=lambda delimiter: counts[delimiter])
            return best if counts[best] > counts[","] else ","
    return ","


def unique_headers(cells: Sequence[str], width: int) -> List[str]:
    headers: List[str] = []
    for index in range(width):
        title = clean_cell(cells[index]) if index < len(cells) else ""
        title = title or "Column %s" % column_letter(index)
        base, number = title, 2
        while title in headers:
            title = "%s (%d)" % (base, number)
            number += 1
        headers.append(title)
    return headers


def find_columns(headers: Sequence[str], chosen: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    """Which header holds the name, website, niche and city ("" when none)."""
    chosen = chosen or {}
    keys = {header: header_key(header) for header in headers}
    found: Dict[str, str] = {}
    for field_name in FIELD_NAMES:
        wanted = (chosen.get(field_name) or "").strip()
        if wanted:
            match = [header for header in headers if keys[header] == header_key(wanted)]
            if not match:
                raise InputError(
                    'leadfinder.toml says the %s is in the column "%s", but the CSV has no such column. '
                    "Its columns are: %s." % (field_name, wanted, ", ".join(headers))
                )
            found[field_name] = match[0]
    taken = set(found.values())
    for field_name in FIELD_NAMES:
        if field_name in found:
            continue
        found[field_name] = ""
        for alias in HEADER_ALIASES[field_name]:
            match = [header for header in headers if keys[header] == alias and header not in taken]
            if match:
                found[field_name] = match[0]
                break
        if not found[field_name]:
            words, not_words = HEADER_WORDS[field_name]
            for header in headers:
                header_words = keys[header].split()
                if header in taken or any(word in header_words for word in not_words):
                    continue
                if any(word in header_words for word in words):
                    found[field_name] = header
                    break
        if found[field_name]:
            taken.add(found[field_name])
    return found


def read_businesses(path: Union[str, Path], chosen_columns: Optional[Mapping[str, str]] = None) -> InputFile:
    """Read every business from the CSV file."""
    path = Path(path).expanduser()
    if not path.is_file():
        raise InputError("Can't find the file %s. Check the name and the folder." % path)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise InputError("Can't read %s: %s" % (path, exc.strerror or exc)) from None
    if raw[:4] == b"PK\x03\x04":
        raise InputError(
            "%s is a spreadsheet file, not a CSV. In Google Sheets use File > Download > "
            "Comma-separated values (.csv); in Excel use File > Save As > CSV UTF-8." % path.name
        )
    text, encoding = decode(raw)
    delimiter = guess_delimiter(text)
    rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))

    header_index = next((i for i, row in enumerate(rows) if any(clean_cell(cell) for cell in row)), None)
    if header_index is None:
        raise InputError("%s is empty." % path.name)
    width = max(len(row) for row in rows)
    headers = unique_headers(rows[header_index], width)
    columns = find_columns(headers, chosen_columns)
    missing = [field_name for field_name in REQUIRED if not columns[field_name]]
    if missing:
        raise InputError(
            "Couldn't find the %s column in %s. Its columns are: %s. Rename the column in your sheet "
            "(for example to \"Business Name\" or \"Website\"), or say which column to use under "
            "[input] in leadfinder.toml." % (" and ".join(missing), path.name, ", ".join(headers))
        )

    result = InputFile(path=path, businesses=[], headers=headers, columns=columns, encoding=encoding,
                       delimiter=delimiter)
    if encoding != "utf-8-sig":
        result.notes.append(
            "The file wasn't saved as UTF-8, so it was read as %s. If accents look wrong, save it as "
            "CSV UTF-8." % {"cp1252": "Windows text", "latin-1": "Latin-1 text"}[encoding]
        )
    for index in range(header_index + 1, len(rows)):
        row_number = index + 1  # the row number you see in the spreadsheet
        cells = [clean_cell(cell) for cell in rows[index]]
        cells += [""] * (width - len(cells))
        if not any(cells):
            result.blank_rows += 1
            continue
        original = dict(zip(headers, cells))
        values = {field_name: original.get(header, "") if header else "" for field_name, header in columns.items()}
        if not values["name"] and not values["website"]:
            result.skipped_rows.append(row_number)
            continue
        result.businesses.append(
            Business(
                row_number=row_number,
                name=values["name"],
                website=values["website"],
                niche=values["niche"],
                city=values["city"],
                original=original,
            )
        )
    if result.skipped_rows:
        result.notes.append(
            "Skipped %d row%s with no business name and no website (row%s %s)."
            % (
                len(result.skipped_rows),
                "" if len(result.skipped_rows) == 1 else "s",
                "" if len(result.skipped_rows) == 1 else "s",
                ", ".join(str(number) for number in result.skipped_rows[:20])
                + (" and more" if len(result.skipped_rows) > 20 else ""),
            )
        )
    if not result.businesses:
        raise InputError("%s has a header row but no businesses below it." % path.name)
    return result
