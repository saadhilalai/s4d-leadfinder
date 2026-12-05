"""Website address handling and the never-visit list."""

import pytest

from leadfinder.domains import (
    classify_host,
    has_explicit_scheme,
    host_of,
    in_scope,
    is_free_email_domain,
    normalize_website,
    registrable_domain,
    site_scope,
)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("joesplumbing.com", "https://joesplumbing.com/"),
        ("www.JoesPlumbing.com", "https://www.joesplumbing.com/"),
        ("http://joesplumbing.com", "http://joesplumbing.com/"),
        ("https://joesplumbing.com/houston", "https://joesplumbing.com/houston"),
        ("  joesplumbing.com/  ", "https://joesplumbing.com/"),
        ("joesplumbing.com (old site)", "https://joesplumbing.com/"),
        ("https://joesplumbing.com:443/", "https://joesplumbing.com/"),
        ("https://joesplumbing.com/#contact", "https://joesplumbing.com/"),
        ("joesplumbing.com.", "https://joesplumbing.com/"),
    ],
)
def test_normalize_website(raw, expected):
    assert normalize_website(raw) == expected


@pytest.mark.parametrize(
    "raw", ["", "  ", "n/a", "N/A", "none", "-", "TBD", "info@joes.com", "joesplumbing", "ftp://joes.com"]
)
def test_normalize_website_rejects_non_addresses(raw):
    assert normalize_website(raw) is None


def test_explicit_scheme():
    assert has_explicit_scheme("http://joes.com")
    assert has_explicit_scheme(" HTTPS://joes.com")
    assert not has_explicit_scheme("joes.com")


@pytest.mark.parametrize(
    "host, expected",
    [
        ("joes.com", "joes.com"),
        ("www.joes.com", "joes.com"),
        ("houston.joes.com", "joes.com"),
        ("www.joes.co.uk", "joes.co.uk"),
        ("joes.tx.us", "joes.tx.us"),
        ("JOES.COM.", "joes.com"),
        ("192.0.2.10", "192.0.2.10"),
    ],
)
def test_registrable_domain(host, expected):
    assert registrable_domain(host) == expected


@pytest.mark.parametrize(
    "url",
    [
        "https://www.google.com/maps/place/Joes+Plumbing",
        "https://maps.google.com/?cid=123",
        "https://www.google.co.uk/maps",
        "https://g.page/joes-plumbing",
        "https://maps.app.goo.gl/abc",
        "https://www.yelp.com/biz/joes-plumbing-houston",
        "https://m.yelp.com/biz/joes",
        "https://www.yelp.ca/biz/joes",
        "https://www.facebook.com/joesplumbing",
        "https://m.facebook.com/joesplumbing",
        "https://www.instagram.com/joes",
        "https://nextdoor.com/pages/joes",
        "https://www.angi.com/companylist/us/tx/houston/joes.htm",
        "https://www.bbb.org/us/tx/houston/profile/plumber/joes",
        "https://joes.business.site/",
        "https://linktr.ee/joes",
    ],
)
def test_directories_are_never_visited(url):
    assert classify_host(host_of(url)).kind == "directory"


def test_extra_never_visit_domains_from_config():
    assert classify_host("www.example-directory.test", ["example-directory.test"]).kind == "directory"
    assert classify_host("www.example-directory.test").kind == "own"


@pytest.mark.parametrize(
    "url, platform",
    [
        ("https://joescleaning.wixsite.com/home", "Wix"),
        ("https://joes.square.site/", "Square"),
        ("https://joes.godaddysites.com/", "GoDaddy"),
        ("https://sites.google.com/view/joes-cleaning", "Google Sites"),
        ("https://joes.weebly.com/", "Weebly"),
    ],
)
def test_website_builders(url, platform):
    kind = classify_host(host_of(url))
    assert kind.kind == "builder"
    assert kind.platform == platform


def test_own_domains_are_not_mistaken_for_directories():
    for host in ("googleplumbing.com", "yelpingdogs.com", "joes-facebook-fixes.com", "www.joes.com"):
        assert classify_host(host).kind == "own", host


def test_site_scope_and_in_scope():
    assert site_scope("https://www.joes.com/") == "joes.com"
    assert in_scope("https://joes.com/contact", "joes.com")
    assert in_scope("http://www.joes.com/about", "joes.com")
    assert not in_scope("https://other.com/contact", "joes.com")
    assert not in_scope("mailto:hi@joes.com", "joes.com")

    # On a shared builder address only their own subdomain is their site.
    scope = site_scope("https://joes.wixsite.com/home")
    assert scope == "joes.wixsite.com"
    assert in_scope("https://joes.wixsite.com/contact", scope)
    assert not in_scope("https://someoneelse.wixsite.com/contact", scope)

    scope = site_scope("https://sites.google.com/view/joes/home")
    assert in_scope("https://sites.google.com/view/joes/contact", scope)
    assert not in_scope("https://sites.google.com/view/other/contact", scope)


def test_free_email_domains():
    assert is_free_email_domain("gmail.com")
    assert is_free_email_domain("Yahoo.com")
    assert not is_free_email_domain("joes.com")
