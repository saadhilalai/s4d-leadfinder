"""Reading the businesses CSV."""

import pytest

from leadfinder.inputs import (
    InputError,
    column_letter,
    find_columns,
    guess_delimiter,
    header_key,
    read_businesses,
)


def csv_file(tmp_path, text, encoding="utf-8", name="businesses.csv"):
    path = tmp_path / name
    path.write_bytes(text.encode(encoding))
    return path


def test_google_sheets_export(tmp_path):
    path = csv_file(
        tmp_path,
        "Business Name,Website,Niche,City,Status\r\n"
        "Acme Plumbing,acmeplumbing.com,Plumbing,Houston,New\r\n"
        '"Bayou Comfort Heating & Air, LLC",www.bayoucomfort.com,HVAC,Katy,"Called, no answer"\r\n',
    )
    found = read_businesses(path)
    assert found.headers == ["Business Name", "Website", "Niche", "City", "Status"]
    assert found.columns == {"name": "Business Name", "website": "Website", "niche": "Niche", "city": "City"}
    first, second = found.businesses
    assert (first.row_number, first.name, first.website, first.niche, first.city) == (
        2, "Acme Plumbing", "acmeplumbing.com", "Plumbing", "Houston")
    assert second.name == "Bayou Comfort Heating & Air, LLC"
    assert second.original["Status"] == "Called, no answer"
    assert found.notes == []


@pytest.mark.parametrize(
    "headers, expected",
    [
        (["Company", "URL", "Category", "Town"], ("Company", "URL", "Category", "Town")),
        (["business_name", "Web Site", "Industry", "CITY"], ("business_name", "Web Site", "Industry", "CITY")),
        (["Name", "Domain"], ("Name", "Domain", "", "")),
        (["Owner Name", "Company Website", "Business", "Trade"], ("Business", "Company Website", "Trade", "")),
        (["Name of Business", "Website (if any)", "City/Town"], ("Name of Business", "Website (if any)", "", "City/Town")),
        # A Google Maps link is never taken as their website.
        (["Business", "Google Maps URL", "Website"], ("Business", "Website", "", "")),
        (["Business", "Website", "URL"], ("Business", "Website", "", "")),  # "Website" is preferred
    ],
)
def test_columns_are_found_from_common_titles(headers, expected):
    found = find_columns(headers)
    assert (found["name"], found["website"], found["niche"], found["city"]) == expected


def test_columns_named_in_the_settings_file(tmp_path):
    path = csv_file(tmp_path, "Lead,Their Site,Kind\nAcme Plumbing,acme.com,Plumbing\n")
    found = read_businesses(path, {"name": "lead", "website": "THEIR SITE", "niche": "Kind"})
    assert (found.businesses[0].name, found.businesses[0].website, found.businesses[0].niche) == (
        "Acme Plumbing", "acme.com", "Plumbing")
    with pytest.raises(InputError, match='says the website is in the column "Site"'):
        read_businesses(path, {"website": "Site"})


def test_missing_columns_are_explained(tmp_path):
    path = csv_file(tmp_path, "Business Name,Phone\nAcme,713-555-0101\n")
    with pytest.raises(InputError) as error:
        read_businesses(path)
    assert "Couldn't find the website column" in str(error.value)
    assert "Its columns are: Business Name, Phone." in str(error.value)


def test_blank_and_empty_rows_keep_the_spreadsheet_row_numbers(tmp_path):
    path = csv_file(
        tmp_path,
        "Business Name,Website,Notes\n"
        "Acme,acme.com,\n"
        ",,\n"
        ",,just a note\n"
        "No Site Movers,,\n"
        ",joes.com,\n",
    )
    found = read_businesses(path)
    assert [(b.row_number, b.name, b.website) for b in found.businesses] == [
        (2, "Acme", "acme.com"), (5, "No Site Movers", ""), (6, "", "joes.com")]
    assert found.blank_rows == 1
    assert found.skipped_rows == [4]
    assert found.notes == ["Skipped 1 row with no business name and no website (row 4)."]


def test_cells_with_line_breaks_count_as_one_row(tmp_path):
    path = csv_file(tmp_path, 'Business Name,Website,Notes\nAcme,acme.com,"line one\nline two"\nBeta,beta.com,\n')
    found = read_businesses(path)
    assert [b.row_number for b in found.businesses] == [2, 3]
    assert found.businesses[0].original["Notes"] == "line one\nline two"


def test_excel_files_with_a_byte_order_mark_or_old_encoding(tmp_path):
    with_bom = read_businesses(csv_file(tmp_path, "﻿Business Name,Website\nJosé's Café,cafe.com\n", name="a.csv"))
    assert with_bom.headers[0] == "Business Name"
    assert with_bom.businesses[0].name == "José's Café"
    assert with_bom.notes == []
    old = read_businesses(csv_file(tmp_path, "Business Name,Website\nJosé's Café,cafe.com\n", "cp1252", "b.csv"))
    assert old.businesses[0].name == "José's Café"
    assert old.encoding == "cp1252"
    assert "wasn't saved as UTF-8" in old.notes[0]


def test_semicolons_and_tabs(tmp_path):
    semicolons = read_businesses(csv_file(tmp_path, "Business Name;Website\nAcme, Inc.;acme.com\n", name="a.csv"))
    assert semicolons.businesses[0].name == "Acme, Inc."
    tabs = read_businesses(csv_file(tmp_path, "Business Name\tWebsite\nAcme\tacme.com\n", name="b.csv"))
    assert tabs.businesses[0].website == "acme.com"
    assert guess_delimiter("Name,Website,Notes; more") == ","


def test_empty_duplicate_and_extra_headers(tmp_path):
    path = csv_file(tmp_path, "Business Name,Website,,Notes,Notes\nAcme,acme.com,x,a,b,extra\n")
    found = read_businesses(path)
    assert found.headers == ["Business Name", "Website", "Column C", "Notes", "Notes (2)", "Column F"]
    assert found.businesses[0].original["Column F"] == "extra"
    assert found.businesses[0].original["Notes (2)"] == "b"


def test_spaces_and_invisible_characters_are_trimmed(tmp_path):
    path = csv_file(tmp_path, "Business Name,Website\n  Acme Plumbing​ , acme.com \n")
    business = read_businesses(path).businesses[0]
    assert (business.name, business.website) == ("Acme Plumbing", "acme.com")


@pytest.mark.parametrize(
    "content, message",
    [
        (b"", "is empty"),
        (b"\n\n", "is empty"),
        (b"Business Name,Website\n", "no businesses below it"),
        (b"PK\x03\x04rest-of-an-xlsx", "is a spreadsheet file, not a CSV"),
    ],
)
def test_unusable_files(tmp_path, content, message):
    path = tmp_path / "businesses.csv"
    path.write_bytes(content)
    with pytest.raises(InputError, match=message):
        read_businesses(path)


def test_missing_file(tmp_path):
    with pytest.raises(InputError, match="Can't find the file"):
        read_businesses(tmp_path / "nope.csv")


def test_small_helpers():
    assert header_key(" Business_Name ") == "business name"
    assert [column_letter(i) for i in (0, 25, 26, 27, 701, 702)] == ["A", "Z", "AA", "AB", "ZZ", "AAA"]
