"""Polite fetching: robots.txt, rate limit, redirects, never-visit list."""

from leadfinder.fetcher import PoliteFetcher, RateLimiter, decode_html
from leadfinder.fixtures import FixtureHttpClient

UA = "S4D-LeadFinder/1.0 (test)"
PAGE = "<html><body><p>Hello</p></body></html>"


def make(routes, clock, **kwargs):
    client = FixtureHttpClient(routes)
    fetcher = PoliteFetcher(client, UA, clock=clock.time, sleep=clock.sleep, **kwargs)
    return client, fetcher


def test_reads_robots_txt_before_the_page(clock):
    client, fetcher = make({"https://a.test/": {"body": PAGE}}, clock)
    result = fetcher.fetch("https://a.test/")
    assert result.ok
    assert "Hello" in result.text
    assert client.requests == ["https://a.test/robots.txt", "https://a.test/"]


def test_robots_txt_is_read_once_per_site(clock):
    client, fetcher = make({"https://a.test/": {"body": PAGE}, "https://a.test/contact": {"body": PAGE}}, clock)
    fetcher.fetch("https://a.test/")
    fetcher.fetch("https://a.test/contact")
    assert client.requests.count("https://a.test/robots.txt") == 1


def test_disallowed_page_is_never_requested(clock):
    routes = {
        "https://a.test/robots.txt": {"body": "User-agent: *\nDisallow: /contact\n"},
        "https://a.test/contact": {"body": PAGE},
    }
    client, fetcher = make(routes, clock)
    result = fetcher.fetch("https://a.test/contact")
    assert result.outcome == "robots_blocked"
    assert "https://a.test/contact" not in client.requests


def test_rules_written_for_us_by_name(clock):
    routes = {
        "https://a.test/robots.txt": {"body": "User-agent: S4D-LeadFinder\nDisallow: /\n\nUser-agent: *\nAllow: /\n"},
        "https://a.test/": {"body": PAGE},
    }
    _, fetcher = make(routes, clock)
    assert fetcher.fetch("https://a.test/").outcome == "robots_blocked"


def test_robots_refusing_bots_blocks_the_site(clock):
    routes = {"https://a.test/robots.txt": {"status": 403}, "https://a.test/": {"body": PAGE}}
    client, fetcher = make(routes, clock)
    result = fetcher.fetch("https://a.test/")
    assert result.outcome == "robots_blocked"
    assert "refuses automated visitors" in result.detail
    assert "https://a.test/" not in client.requests


def test_robots_server_error_blocks_the_site(clock):
    routes = {"https://a.test/robots.txt": {"status": 503}, "https://a.test/": {"body": PAGE}}
    client, fetcher = make(routes, clock)
    assert fetcher.fetch("https://a.test/").outcome == "robots_blocked"
    assert "https://a.test/" not in client.requests


def test_unreachable_site(clock):
    routes = {"https://a.test/robots.txt": {"error": "connection refused", "error_kind": "refused"}}
    _, fetcher = make(routes, clock)
    result = fetcher.fetch("https://a.test/")
    assert result.outcome == "network_error"
    assert result.error_kind == "refused"


def test_redirect_is_followed_with_robots_checked_for_the_new_site(clock):
    routes = {
        "https://a.test/": {"status": 301, "headers": {"Location": "https://www.a.test/"}},
        "https://www.a.test/robots.txt": {"body": "User-agent: *\nDisallow: /private\n"},
        "https://www.a.test/": {"body": PAGE},
    }
    client, fetcher = make(routes, clock)
    result = fetcher.fetch("https://a.test/")
    assert result.ok
    assert result.final_url == "https://www.a.test/"
    assert "https://www.a.test/robots.txt" in client.requests


def test_redirect_into_a_disallowed_page_stops(clock):
    routes = {
        "https://a.test/": {"status": 302, "headers": {"Location": "/private/home"}},
        "https://a.test/robots.txt": {"body": "User-agent: *\nDisallow: /private\n"},
        "https://a.test/private/home": {"body": PAGE},
    }
    client, fetcher = make(routes, clock)
    assert fetcher.fetch("https://a.test/").outcome == "robots_blocked"
    assert "https://a.test/private/home" not in client.requests


def test_redirect_to_a_directory_is_not_followed(clock):
    routes = {"https://a.test/": {"status": 301, "headers": {"Location": "https://www.facebook.com/a"}}}
    client, fetcher = make(routes, clock)
    result = fetcher.fetch("https://a.test/")
    assert result.outcome == "directory_redirect"
    assert not any("facebook" in url for url in client.requests)


def test_directory_address_is_never_requested(clock):
    client, fetcher = make({}, clock)
    result = fetcher.fetch("https://www.yelp.com/biz/joes")
    assert result.outcome == "directory"
    assert client.requests == []


def test_extra_never_visit_domains(clock):
    client, fetcher = make({}, clock, never_visit=["mydirectory.test"])
    assert fetcher.fetch("https://www.mydirectory.test/x").outcome == "directory"
    assert client.requests == []


def test_too_many_redirects(clock):
    routes = {"https://a.test/%d" % i: {"status": 302, "headers": {"Location": "/%d" % (i + 1)}} for i in range(10)}
    _, fetcher = make(routes, clock)
    assert fetcher.fetch("https://a.test/0").outcome == "too_many_redirects"


def test_http_error_and_not_html(clock):
    routes = {
        "https://a.test/gone": {"status": 410},
        "https://a.test/menu.pdf": {"body": "%PDF-1.4", "headers": {"Content-Type": "application/pdf"}},
    }
    _, fetcher = make(routes, clock)
    gone = fetcher.fetch("https://a.test/gone")
    assert gone.outcome == "http_error" and gone.status == 410
    assert fetcher.fetch("https://a.test/menu.pdf").outcome == "not_html"


def test_same_site_requests_are_spaced_out(clock):
    routes = {"https://a.test/": {"body": PAGE}, "https://a.test/contact": {"body": PAGE}}
    _, fetcher = make(routes, clock, min_delay=2.0)
    fetcher.fetch("https://a.test/")
    fetcher.fetch("https://a.test/contact")
    # robots.txt at once, then the homepage 2s later, then the contact page 2s after that
    assert clock.sleeps == [2.0, 2.0]


def test_different_sites_do_not_wait_for_each_other(clock):
    routes = {"https://a.test/": {"body": PAGE}, "https://b.test/": {"body": PAGE}}
    _, fetcher = make(routes, clock, min_delay=2.0)
    fetcher.fetch("https://a.test/")
    waited_before = len(clock.sleeps)
    clock.now += 0  # no time passes
    fetcher.fetch("https://b.test/")
    # b.test's robots.txt goes straight away; only its homepage waits for b.test itself
    assert clock.sleeps[waited_before:] == [2.0]


def test_crawl_delay_is_honoured_and_capped(clock):
    routes = {
        "https://slow.test/robots.txt": {"body": "User-agent: *\nCrawl-delay: 10\n"},
        "https://slow.test/": {"body": PAGE},
        "https://slow.test/contact": {"body": PAGE},
        "https://slower.test/robots.txt": {"body": "User-agent: *\nCrawl-delay: 600\n"},
        "https://slower.test/": {"body": PAGE},
        "https://slower.test/contact": {"body": PAGE},
    }
    _, fetcher = make(routes, clock, min_delay=2.0, max_crawl_delay=30.0)
    fetcher.fetch("https://slow.test/")
    fetcher.fetch("https://slow.test/contact")
    assert clock.sleeps[-1] == 10.0
    fetcher.fetch("https://slower.test/")
    fetcher.fetch("https://slower.test/contact")
    assert clock.sleeps[-1] == 30.0


def test_rate_limiter_reserves_slots():
    now = [0.0]
    slept = []
    limiter = RateLimiter(3.0, clock=lambda: now[0], sleep=slept.append)
    assert limiter.wait("a.test") == 0
    assert limiter.wait("a.test") == 3.0
    assert limiter.wait("a.test") == 6.0
    assert limiter.wait("b.test") == 0
    assert slept == [3.0, 6.0]


def test_decode_html_charsets():
    assert decode_html("café".encode("utf-8")) == "café"
    assert decode_html("café".encode("cp1252"), "ISO-8859-1") == "café"
    assert decode_html(b'<meta charset="windows-1252"><p>caf\xe9</p>') == '<meta charset="windows-1252"><p>café</p>'
    assert decode_html(b"\xef\xbb\xbf<p>hi</p>", "iso-8859-1") == "<p>hi</p>"
    assert decode_html("café".encode("utf-8"), "no-such-charset") == "café"


def test_redirect_off_the_site_is_not_followed_when_asked_to_stay(clock):
    routes = {
        "https://a.test/contact": {"status": 302, "headers": {"Location": "https://forms.other.test/a"}},
        "https://forms.other.test/a": {"body": PAGE},
    }
    client, fetcher = make(routes, clock)
    result = fetcher.fetch("https://a.test/contact", stay_on_site="a.test")
    assert result.outcome == "left_site"
    assert "forms.other.test" in result.detail
    assert not any("other.test" in url for url in client.requests)


def test_redirect_within_the_site_is_followed_when_asked_to_stay(clock):
    routes = {
        "https://a.test/contact": {"status": 301, "headers": {"Location": "https://www.a.test/contact-us"}},
        "https://www.a.test/contact-us": {"body": PAGE},
    }
    _, fetcher = make(routes, clock)
    assert fetcher.fetch("https://a.test/contact", stay_on_site="a.test").ok
