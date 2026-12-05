"""Reading whole websites, using the saved pages of the demo businesses."""

import pytest

from leadfinder.fetcher import PoliteFetcher
from leadfinder.fixtures import FixtureHttpClient
from leadfinder.html_page import parse_page
from leadfinder.models import Business
from leadfinder.website import check_website, find_about_link, find_contact_link, homepage_addresses


@pytest.fixture
def web(fixtures_dir, clock):
    client = FixtureHttpClient.from_manifest(fixtures_dir / "web" / "manifest.json")
    fetcher = PoliteFetcher(client, "S4D-LeadFinder/1.0 (+test)", min_delay=2.0, clock=clock.time, sleep=clock.sleep)
    return client, fetcher


def check(web, name, website, **kwargs):
    client, fetcher = web
    return check_website(Business(2, name, website), fetcher, **kwargs)


def requested(web):
    return web[0].requests


# --------------------------------------------------------------------- finding the contact and about pages


def links_page(body):
    return parse_page("<html><body>%s</body></html>" % body, "https://joes.test/", "homepage")


def test_contact_link_wording_beats_other_links():
    page = links_page(
        '<a href="/free-estimate">Free estimate</a><a href="/reach-us">Contact Us</a>'
        '<a href="https://other.test/contact">Contact</a><a href="#contact">Contact</a>'
    )
    assert find_contact_link([page], "joes.test", exclude=["https://joes.test/"]) == "https://joes.test/reach-us"


def test_contact_link_ignores_files_and_other_sites():
    page = links_page('<a href="/contact.pdf">Contact sheet</a><a href="https://other.test/contact">Contact</a>')
    assert find_contact_link([page], "joes.test") is None


def test_about_link():
    page = links_page(
        '<a href="/services">Learn more about our drain cleaning services today</a>'
        '<a href="/meet-the-owner">Meet the Owner</a><a href="/about">About</a>'
    )
    assert find_about_link([page], "joes.test") == "https://joes.test/about"


def test_homepage_addresses_to_try():
    assert homepage_addresses("https://joes.test/", "joes.test") == [
        "https://joes.test/",
        "https://www.joes.test/",
        "http://joes.test/",
        "http://www.joes.test/",
    ]
    assert homepage_addresses("https://www.joes.test/houston", "www.joes.test/houston") == [
        "https://www.joes.test/houston",
        "http://www.joes.test/houston",
    ]
    assert homepage_addresses("https://joes.test/", "https://joes.test") == ["https://joes.test/"]
    assert homepage_addresses("https://joes.wixsite.com/site", "joes.wixsite.com/site")[1] == "http://joes.wixsite.com/site"


# --------------------------------------------------------------------- the demo businesses


def test_full_site_with_owner_on_the_about_page(web):
    site = check(web, "Acme Plumbing", "acmeplumbing.test")
    assert site.status == "ok"
    assert [(p.kind, p.outcome) for p in site.pages] == [("homepage", "ok"), ("contact", "ok"), ("about", "ok")]
    assert site.phone == "(713) 555-0101"
    assert site.phone_shown.value and site.contact_form.value
    assert site.after_hours.value and site.emergency_service.value
    assert site.online_booking.value is False and site.chat_widget.value is False
    assert site.reviews_link.detail == "link to Google reviews on the homepage"
    assert site.public_email == "info@acmeplumbing.test"
    assert "hello@brightpixel.test" not in site.other_emails  # the web designer's address
    assert site.owner_first_name == "Mike"
    assert site.owner_evidence.startswith('The about page says: "Hi, I\'m Mike Alvarez, owner of Acme Plumbing.')


def test_about_page_is_not_read_when_the_owner_is_already_known(web):
    site = check(web, "Bayou Comfort Heating & Air", "www.bayoucomfort.test")
    assert site.owner_first_name == "Sarah"
    assert [p.kind for p in site.pages] == ["homepage", "contact"]
    assert site.chat_widget.detail == "Podium chat on the homepage"
    assert site.online_booking.detail == "ServiceTitan booking on the homepage"
    assert site.after_hours.value is False  # "Day & Night" is a brand; "within 24 hours" is not 24/7
    assert site.emergency_service.value is False  # "Non-emergency" only
    assert site.public_email == "service@bayoucomfort.test"
    assert site.other_emails == ["careers@bayoucomfort.test"]


def test_about_page_is_never_read_when_switched_off(web):
    site = check(web, "Acme Plumbing", "acmeplumbing.test", read_about_page=False)
    assert site.owner_first_name == ""
    assert "https://acmeplumbing.test/about-us/" not in requested(web)


def test_website_builder_site(web):
    site = check(web, "Sparkle Clean Houston", "https://sparklecleanhtx.wixsite.com/sparkle")
    assert site.platform == "Wix"
    assert site.contact_form.value is True  # a form drawn without a <form> tag
    assert site.online_booking.detail == '"Book Now" button on the homepage'
    assert site.public_email == "sparklecleanhtx@gmail.com"
    assert site.owner_first_name == "Lupe"


def test_robots_txt_saying_no_means_the_homepage_is_never_requested(web):
    site = check(web, "Closed Door Roofing", "closeddoorroofing.test")
    assert site.status == "robots_blocked"
    assert requested(web) == ["https://closeddoorroofing.test/robots.txt"]
    assert site.phone_shown.value is None  # unknown, not "no"
    assert "robots.txt" in site.notes[0]


def test_contact_page_blocked_by_robots_txt_is_never_requested(web):
    site = check(web, "Picky Pest Control", "pickypest.test")
    assert site.status == "ok"
    assert "https://pickypest.test/contact" not in requested(web)
    assert ("contact", "robots_blocked") in [(p.kind, p.outcome) for p in site.pages]
    assert site.contact_form.detail == "no contact form on the homepage"
    assert site.after_hours.detail == 'says "Evenings & weekends available." on the homepage'
    assert site.reviews_link.detail == 'link to a "Reviews" page on their site on the homepage'
    assert site.public_email == "" and site.owner_first_name == ""


def test_owner_operated_and_family_owned_give_no_name(web):
    site = check(web, "Gulf Coast Electric", "gulfcoastelectric.test")
    assert site.owner_first_name == ""
    assert site.online_booking.detail == "Housecall Pro booking on the homepage"
    assert site.chat_widget.detail == "Tawk.to chat on the homepage"
    assert site.after_hours.detail == 'says "24-Hour Emergency Electrician in Pearland" on the homepage'
    assert site.public_email == "office@gulfcoastelectric.test"


def test_unreachable_site_tries_www_but_not_http_on_a_missing_host(web):
    site = check(web, "Ghost Garage Doors", "ghostgaragedoors.test")
    assert site.status == "unreachable"
    assert requested(web) == [
        "https://ghostgaragedoors.test/robots.txt",
        "https://www.ghostgaragedoors.test/robots.txt",
    ]
    assert "could not be found" in site.notes[0]


def test_directory_link_is_never_visited(web):
    site = check(web, "Lone Star Lawn", "https://www.yelp.com/biz/lone-star-lawn-houston")
    assert site.status == "directory"
    assert requested(web) == []
    assert "never visits" in site.notes[0]


@pytest.mark.parametrize(
    "cell, note",
    [
        ("", "No website listed in the sheet."),
        ("n/a", 'No usable website address in the sheet ("n/a").'),
        ("joe@joes.test", "The website column holds an email address, not a website."),
    ],
)
def test_no_website(web, cell, note):
    site = check(web, "Bluebonnet Movers", cell)
    assert site.status == "no_website"
    assert site.notes == [note]
    assert requested(web) == []


def test_newsletter_form_is_not_a_contact_form_and_a_first_name_alone_is_not_an_owner(web):
    site = check(web, "Quiet Landscaping", "quietlandscaping.test")
    assert site.contact_form.value is False
    assert site.phone_shown.value is False
    assert site.public_email == "carlos@quietlandscaping.test"
    assert site.owner_first_name == ""  # "Hi, I'm Carlos!" doesn't say he owns it


def test_cloudflare_email_and_owner_on_the_homepage(web):
    site = check(web, "Shield Locksmith", "shieldlocksmith.test")
    assert site.public_email == "help@shieldlocksmith.test"
    assert site.owner_first_name == "Dave"
    assert site.reviews_link.detail == "link to Yelp on the homepage"
    assert not any("yelp" in url for url in requested(web))
    assert "No contact page link found" in site.notes[0]


def test_site_that_needs_javascript(web):
    site = check(web, "Brightside Painting", "brightsidepainting.test")
    assert site.status == "ok"
    assert site.chat_widget.value is True
    assert site.phone_shown.value is None and site.contact_form.value is None
    assert any("JavaScript" in note for note in site.notes)


def test_redirect_to_facebook_is_not_followed(web):
    site = check(web, "Lone Pine Fencing", "movedfencing.test")
    assert site.status == "directory_redirect"
    assert not any("facebook" in url for url in requested(web))


def test_old_site_without_working_https_is_read_over_http(web):
    site = check(web, "Old School Auto Repair", "oldschoolauto.test")
    assert site.status == "ok"
    assert site.final_url == "http://oldschoolauto.test/"
    assert [p.outcome for p in site.pages if p.kind == "homepage"] == ["network_error", "network_error", "ok"]
    assert site.public_email == "oldschoolauto@yahoo.com"
    assert site.owner_first_name == "Rusty"
    assert site.contact_form.value is False


def test_explicit_https_in_the_sheet_is_not_swapped_for_http(web):
    site = check(web, "Old School Auto Repair", "https://oldschoolauto.test")
    assert site.status == "unreachable"
    assert not any(url.startswith("http://") for url in requested(web))


def test_booking_service_form_service_and_written_out_email(web):
    site = check(web, "Splitkey Pools", "splitkeypools.test")
    assert site.online_booking.detail == "Jobber booking on the homepage"
    assert site.contact_form.detail == "JotForm form on the contact page"
    assert site.public_email == "kevin@splitkeypools.test"
    assert site.owner_first_name == "Kevin"


def test_meet_the_owner_heading(web):
    site = check(web, "Nullmail Handyman", "nullmailhandyman.test")
    assert site.owner_first_name == "Tom"
    assert site.public_email == ""


def test_pages_are_spaced_out_and_robots_read_first(web, clock):
    check(web, "Acme Plumbing", "acmeplumbing.test")
    assert requested(web) == [
        "https://acmeplumbing.test/robots.txt",
        "https://acmeplumbing.test/",
        "https://acmeplumbing.test/contact/",
        "https://acmeplumbing.test/about-us/",
    ]
    assert clock.sleeps == [2.0, 2.0, 2.0]
