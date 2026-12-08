"""The settings file (leadfinder.toml)."""

import textwrap

import pytest

from leadfinder.config import (
    DEFAULT_COLUMNS,
    DEFAULT_DETAILS_COLUMNS,
    REPO_DIR,
    ConfigError,
    Settings,
    find_config,
    load_settings,
    settings_from_dict,
)
from leadfinder.output import FIELDS


def write(tmp_path, text):
    path = tmp_path / "leadfinder.toml"
    path.write_text(textwrap.dedent(text), encoding="utf-8")
    return path


def test_the_shipped_settings_file_is_valid_and_matches_the_defaults():
    settings = load_settings(REPO_DIR / "leadfinder.toml")
    assert settings.columns == list(DEFAULT_COLUMNS)
    assert settings.details_columns == list(DEFAULT_DETAILS_COLUMNS)
    assert settings.keep_other_input_columns is True
    assert settings.seconds_between_pages == 2
    assert settings.businesses_at_once == 4
    assert settings.read_about_page is True


def test_default_columns_only_use_known_fields():
    for columns in (DEFAULT_COLUMNS, DEFAULT_DETAILS_COLUMNS):
        for _, name in columns:
            assert name == "" or name.startswith("text: ") or name in FIELDS, name
        assert len({title for title, _ in columns}) == len(columns)
    assert all(name in FIELDS for _, name in DEFAULT_DETAILS_COLUMNS)


def test_blank_and_fixed_text_columns(tmp_path):
    settings = load_settings(write(tmp_path, '''
        [columns]
        "Lead ID" = ""
        "Business name" = "name"
        "Status" = "text: New"
        "Stage" = "text:"

        [details_columns]
        "Name" = "name"
        "Score" = "email_fix_score"
    '''))
    assert settings.columns == [("Lead ID", ""), ("Business name", "name"), ("Status", "text: New"), ("Stage", "")]
    assert settings.details_columns == [("Name", "name"), ("Score", "email_fix_score")]


def test_no_settings_file_means_built_in_defaults():
    assert load_settings(None) == Settings()


def test_columns_come_out_in_the_order_written_with_their_titles(tmp_path):
    path = write(tmp_path, '''
        [columns]
        "First Line" = "first_line"
        "Company" = "name"
        "Status" = "input: Status"
        "Fit for Email Fix" = "Email Fix Fit"
    ''')
    assert load_settings(path).columns == [
        ("First Line", "first_line"),
        ("Company", "name"),
        ("Status", "input: Status"),
        ("Fit for Email Fix", "email_fix_fit"),  # field names may be written like titles
    ]


def test_curly_quotes_from_textedit_are_fine(tmp_path):
    # TextEdit on a Mac often turns " into curly quotes while you type.
    path = write(tmp_path, '[columns]\n\u201cCompany\u201d = \u201cname\u201d\n"Joe\u2019s Notes" = "notes"\n')
    assert load_settings(path).columns == [("Company", "name"), ("Joe\u2019s Notes", "notes")]


def test_a_byte_order_mark_is_fine(tmp_path):
    path = tmp_path / "leadfinder.toml"
    path.write_bytes(b'\xef\xbb\xbf[columns]\n"Company" = "name"\n')
    assert load_settings(path).columns == [("Company", "name")]


@pytest.mark.parametrize(
    "content, message",
    [
        (b"\xff\xfe[\x00c\x00", "isn't plain text"),
        (b"{\\rtf1\\ansi\\ansicpg1252 [columns]\\\n}", "Format > Make Plain Text"),
    ],
)
def test_a_file_that_is_not_plain_text_is_explained(tmp_path, content, message):
    path = tmp_path / "leadfinder.toml"
    path.write_bytes(content)
    with pytest.raises(ConfigError) as error:
        load_settings(path)
    assert message in str(error.value)


def test_only_the_parts_given_change(tmp_path):
    path = write(tmp_path, '''
        [checks]
        seconds_between_pages = 3.5
        contact = " https://www.example.com "
        never_visit = ["Kudzu.com"]
    ''')
    settings = load_settings(path)
    assert settings.columns == list(DEFAULT_COLUMNS)
    assert settings.seconds_between_pages == 3.5
    assert settings.contact == "https://www.example.com"
    assert settings.never_visit == ["kudzu.com"]
    assert settings.source == "leadfinder.toml"


@pytest.mark.parametrize(
    "text, message",
    [
        ('[columns]\n"Name" = "business_nme"\n', 'asks for "business_nme", which the tool doesn\'t know.'),
        ('[columns]\n"Fit" = "email_fix_fitt"\n', 'Did you mean "email_fix_fit"?'),
        ('[columns]\n"Status" = "input:"\n', 'says "input:" but not which input column'),
        ('[columns]\n"Name" = 3\n', 'needs a field in quotes'),
        ('[details_columns]\n"Name" = "nam"\n', 'asks for "nam"'),
        ('[columns]\n', '[columns] is empty'),
        ('[colums]\n"Name" = "name"\n', 'Unknown part [colums]'),
        ('[checks]\nseconds_between_page = 2\n', 'Unknown setting "seconds_between_page" in [checks]. Did you mean "seconds_between_pages"?'),
        ('[checks]\nseconds_between_pages = 0.2\n', 'must be between 1 and 60'),
        ('[checks]\nbusinesses_at_once = 20\n', 'must be between 1 and 8'),
        ('[checks]\nbusinesses_at_once = 2.5\n', 'must be a whole number'),
        ('[checks]\nread_about_page = "yes"\n', 'must be true or false'),
        ('[checks]\ntimeout_seconds = true\n', 'must be a number, not true'),
        ('[checks]\nnever_visit = "kudzu.com"\n', 'must be a list'),
        ('[output]\nkeep_other_input_columns = 1\n', 'must be true or false'),
        ('[columns]\n"Name" = "name\n', 'has a typing mistake'),
        ('[columns]\n"Name" = "name"\n"Name" = "website"\n', 'has a typing mistake'),
    ],
)
def test_mistakes_are_explained(tmp_path, text, message):
    with pytest.raises(ConfigError) as error:
        load_settings(write(tmp_path, text))
    assert message in str(error.value)


def test_find_config(tmp_path, monkeypatch):
    with pytest.raises(ConfigError, match="Can't find the settings file"):
        find_config(tmp_path / "missing.toml")
    explicit = write(tmp_path, "")
    assert find_config(explicit) == explicit
    monkeypatch.chdir(tmp_path)
    assert find_config() == tmp_path / "leadfinder.toml"  # the folder you run it from comes first
    (tmp_path / "leadfinder.toml").unlink()
    assert find_config() == REPO_DIR / "leadfinder.toml"


def test_input_column_names():
    settings = settings_from_dict({"input": {"name_column": "Company", "website_column": "Site"}})
    assert settings.input_column_names == {"name": "Company", "website": "Site", "niche": "", "city": ""}
