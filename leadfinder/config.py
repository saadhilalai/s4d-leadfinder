"""Settings, read from one file: leadfinder.toml.

The most useful part is [columns]: the columns of the results CSV, in
order, with their titles. Every setting has a default, so the file only
needs what you want to change, and the tool also runs without it.
"""

from __future__ import annotations

import difflib
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

from .output import FIELDS, input_column_of, normalize_field_name, text_of

if sys.version_info >= (3, 11):
    import tomllib
else:  # Python 3.9 and 3.10
    import tomli as tomllib

CONFIG_NAME = "leadfinder.toml"
REPO_DIR = Path(__file__).resolve().parent.parent

# The columns of your Google Sheet tracker, in its order. Used when the
# settings file has no [columns] part; the shipped leadfinder.toml is the
# same. "" leaves the column blank; "text: New" writes "New" in every row.
DEFAULT_COLUMNS: Tuple[Tuple[str, str], ...] = (
    ("Lead ID", ""),
    ("Business name", "name"),
    ("Niche", "niche"),
    ("City", "city"),
    ("Website", "website"),
    ("Contact name", "owner_first_name"),
    ("Contact role", "contact_role"),
    ("Email", "public_email"),
    ("Phone", "phone"),
    ("Where we found them", "email_found_on"),
    ("Approx. team size", ""),
    ("What they do by hand now", "by_hand_note"),
    ("Problems we found", "problems_found"),
    ("Recommended package", "recommended_package"),
    ("Sample or proof link", "proof_link"),
    ("Email subject", "subject_line"),
    ("Email body", "email_body"),
    ("Fit score (1-5)", "fit_score_1_to_5"),
    ("Vetted by", ""),
    ("Vetted date", ""),
    ("Status", "text: New"),
    ("Date sent", ""),
    ("Follow-up 1 date", ""),
    ("Follow-up 2 date", ""),
    ("Reply date", ""),
    ("Reply summary", ""),
    ("Next step", ""),
    ("Setup value $", ""),
    ("Monthly value $", ""),
    ("Notes", "fit_notes"),
    ("Follow-up 1 (day 3)", ""),
    ("Follow-up 2 (day 7)", ""),
)

# The second, "full details" CSV: everything the tool found. Used when the
# settings file has no [details_columns] part; the shipped leadfinder.toml
# is the same.
DEFAULT_DETAILS_COLUMNS: Tuple[Tuple[str, str], ...] = (
    ("Row", "row"),
    ("Business Name", "name"),
    ("Website", "website"),
    ("Niche", "niche"),
    ("City", "city"),
    ("Owner First Name", "owner_first_name"),
    ("Contact Role", "contact_role"),
    ("Owner Name Source", "owner_source"),
    ("Public Email", "public_email"),
    ("Email Found On", "email_found_on"),
    ("Other Emails", "other_emails"),
    ("Phone", "phone"),
    ("Recommended Package", "recommended_package"),
    ("Fit Score (1-5)", "fit_score_1_to_5"),
    ("Email Fix Fit", "email_fix_fit"),
    ("Email Fix Score", "email_fix_score"),
    ("Email Fix Reason", "email_fix_reason"),
    ("Never Miss Fit", "never_miss_fit"),
    ("Never Miss Score", "never_miss_score"),
    ("Never Miss Reason", "never_miss_reason"),
    ("Lead With", "lead_with"),
    ("Greeting", "greeting"),
    ("First Line", "first_line"),
    ("Subject Line", "subject_line"),
    ("Email Body", "email_body"),
    ("Email Fix Line", "email_fix_line"),
    ("Never Miss Line", "never_miss_line"),
    ("Sample or Proof Link", "proof_link"),
    ("Problems Found", "problems_found"),
    ("Email Domain", "email_domain"),
    ("Email Check", "email_check"),
    ("Fake-Email Protection (DMARC)", "fake_email_protection"),
    ("DMARC Record", "dmarc_record"),
    ("Approved Senders (SPF)", "spf"),
    ("SPF Problem", "spf_problem"),
    ("SPF Record", "spf_record"),
    ("Email Signature (DKIM)", "dkim"),
    ("Email Provider", "email_provider"),
    ("What They Do By Hand", "by_hand_note"),
    ("Website Status", "website_status"),
    ("Website Read", "website_read"),
    ("Website Builder", "website_builder"),
    ("Phone Shown", "phone_shown"),
    ("Contact Form", "contact_form"),
    ("Online Booking", "online_booking"),
    ("Online Booking Detail", "online_booking_detail"),
    ("Chat Widget", "chat_widget"),
    ("Chat Widget Detail", "chat_widget_detail"),
    ("24/7 or After-Hours", "after_hours"),
    ("After-Hours Wording", "after_hours_quote"),
    ("Emergency Service", "emergency_service"),
    ("Emergency Wording", "emergency_quote"),
    ("Answering Service", "answering_service"),
    ("Answering Wording", "answering_quote"),
    ("Reviews Link", "reviews_link"),
    ("Reviews Link Detail", "reviews_link_detail"),
    ("Notes", "notes"),
    ("Checked At", "checked_at"),
)


class ConfigError(ValueError):
    """A problem with the settings file, explained in plain words."""


@dataclass
class Settings:
    columns: List[Tuple[str, str]] = field(default_factory=lambda: list(DEFAULT_COLUMNS))
    details_columns: List[Tuple[str, str]] = field(default_factory=lambda: list(DEFAULT_DETAILS_COLUMNS))
    keep_other_input_columns: bool = True
    # Which input column holds each thing ("" = find it from the header).
    name_column: str = ""
    website_column: str = ""
    niche_column: str = ""
    city_column: str = ""
    # Checking
    seconds_between_pages: float = 2.0
    timeout_seconds: float = 15.0
    businesses_at_once: int = 4
    read_about_page: bool = True
    contact: str = ""
    never_visit: List[str] = field(default_factory=list)
    source: str = "built-in defaults"

    @property
    def input_column_names(self) -> Dict[str, str]:
        return {
            "name": self.name_column,
            "website": self.website_column,
            "niche": self.niche_column,
            "city": self.city_column,
        }


# section -> setting -> (type check, plain type name)
_NUMBER = (int, float)
SECTIONS: Dict[str, Dict[str, Tuple[Any, str]]] = {
    "input": {
        "name_column": (str, "text in quotes"),
        "website_column": (str, "text in quotes"),
        "niche_column": (str, "text in quotes"),
        "city_column": (str, "text in quotes"),
    },
    "columns": {},  # checked separately
    "details_columns": {},  # checked separately
    "output": {
        "keep_other_input_columns": (bool, "true or false"),
    },
    "checks": {
        "seconds_between_pages": (_NUMBER, "a number"),
        "timeout_seconds": (_NUMBER, "a number"),
        "businesses_at_once": (int, "a whole number"),
        "read_about_page": (bool, "true or false"),
        "contact": (str, "text in quotes"),
        "never_visit": (list, 'a list such as ["kudzu.com", "citysquares.com"]'),
    },
}
LIMITS = {
    "seconds_between_pages": (1, 60),  # never faster than one page a second per site
    "timeout_seconds": (3, 120),
    "businesses_at_once": (1, 8),
}


def _suggest(word: str, choices: List[str]) -> str:
    close = difflib.get_close_matches(word, choices, n=1, cutoff=0.6)
    return ' Did you mean "%s"?' % close[0] if close else ""


def _check_value(section: str, key: str, value: Any) -> Any:
    expected, plain = SECTIONS[section][key]
    if isinstance(value, bool) and expected is not bool:
        raise ConfigError("%s in [%s] must be %s, not %s." % (key, section, plain, str(value).lower()))
    if not isinstance(value, expected):
        raise ConfigError("%s in [%s] must be %s." % (key, section, plain))
    if key in LIMITS:
        low, high = LIMITS[key]
        if not low <= value <= high:
            raise ConfigError("%s in [%s] must be between %s and %s (it is %s)." % (key, section, low, high, value))
    if key == "never_visit":
        if not all(isinstance(item, str) and item.strip() for item in value):
            raise ConfigError('never_visit in [checks] must be a list of web addresses in quotes, such as ["kudzu.com"].')
        value = [item.strip().lower() for item in value]
    if isinstance(value, str):
        value = value.strip()
    return value


def _read_columns(table: Any, section: str = "columns") -> List[Tuple[str, str]]:
    if not isinstance(table, dict):
        raise ConfigError('[%s] must be a list of lines like "Column title" = "field".' % section)
    if not table:
        raise ConfigError("[%s] is empty: list at least one column." % section)
    columns = []
    for title, name in table.items():
        if not isinstance(name, str):
            raise ConfigError(
                'The column "%s" needs a field in quotes, such as "Business Name" = "name" '
                '(or "" to leave it blank).' % title
            )
        if not title.strip():
            raise ConfigError('Every column needs a title: "" = "%s" has none.' % name)
        text = text_of(name)
        if text is not None:
            columns.append((title.strip(), "text: " + text if text else ""))
            continue
        header = input_column_of(name)
        if header is not None:
            if not header:
                raise ConfigError('The column "%s" says "input:" but not which input column to copy.' % title)
            columns.append((title.strip(), "input: " + header))
            continue
        field_name = normalize_field_name(name)
        if field_name not in FIELDS:
            raise ConfigError(
                'The column "%s" asks for "%s", which the tool doesn\'t know.%s The list of fields is in FIELDS.md.'
                % (title, name, _suggest(field_name, sorted(FIELDS)))
            )
        columns.append((title.strip(), field_name))
    return columns


def settings_from_dict(data: Dict[str, Any], source: str = "settings") -> Settings:
    settings = Settings(source=source)
    for section, values in data.items():
        if section not in SECTIONS:
            raise ConfigError(
                "Unknown part [%s] in %s.%s The parts are: %s."
                % (section, source, _suggest(section, list(SECTIONS)), ", ".join("[%s]" % s for s in SECTIONS))
            )
        if section in ("columns", "details_columns"):
            setattr(settings, section, _read_columns(values, section))
            continue
        if not isinstance(values, dict):
            raise ConfigError("[%s] in %s must be a part with settings below it." % (section, source))
        for key, value in values.items():
            if key not in SECTIONS[section]:
                raise ConfigError(
                    'Unknown setting "%s" in [%s].%s The settings there are: %s.'
                    % (key, section, _suggest(key, list(SECTIONS[section])), ", ".join(SECTIONS[section]))
                )
            setattr(settings, key, _check_value(section, key, value))
    return settings


def find_config(explicit: Optional[Union[str, Path]] = None) -> Optional[Path]:
    """The settings file to use: the one given, else leadfinder.toml here or in the tool's folder."""
    if explicit:
        path = Path(explicit).expanduser()
        if not path.is_file():
            raise ConfigError("Can't find the settings file %s." % path)
        return path
    for folder in (Path.cwd(), REPO_DIR):
        candidate = folder / CONFIG_NAME
        if candidate.is_file():
            return candidate
    return None


def load_settings(path: Optional[Union[str, Path]]) -> Settings:
    """Read the settings file (built-in defaults when there is none)."""
    if path is None:
        return Settings()
    path = Path(path)
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except OSError as exc:
        raise ConfigError("Can't read the settings file %s: %s" % (path, exc.strerror or exc)) from None
    except UnicodeDecodeError:
        raise ConfigError("%s isn't plain text. Save it as plain text (UTF-8) and try again." % path.name) from None
    if text.lstrip().startswith("{\\rtf"):
        raise ConfigError(
            "%s was saved as formatted (rich) text. In TextEdit choose Format > Make Plain Text, "
            "save it and try again." % path.name
        )
    try:
        data = tomllib.loads(straighten_quotes(text))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(
            "%s has a typing mistake: %s. Check the quotes and the = sign on that line." % (path.name, exc)
        ) from None
    return settings_from_dict(data, source=path.name)


def straighten_quotes(text: str) -> str:
    """Turn curly double quotes back into straight ones.

    Text editors such as TextEdit on a Mac often change " into “ or ”
    while you type, which would otherwise break the settings file.
    """
    return text.replace("\u201c", '"').replace("\u201d", '"')
