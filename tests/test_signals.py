"""Website signals: phone, contact form, booking, chat, 24/7 claims, reviews."""

import pytest

from leadfinder.html_page import parse_page
from leadfinder.signals import (
    classify_form,
    detect_signals,
    find_after_hours,
    find_answering_service,
    find_chat_widget,
    find_contact_form,
    find_emergency_service,
    find_online_booking,
    find_phone,
    find_reviews_link,
    phone_from_tel_link,
    phones_in_text,
    url_matches,
)

HOME = "https://joes.test/"
FILLER = "<p>" + "We fix leaks, clogs and water heaters all over Houston. " * 3 + "</p>"


def home(body, head=""):
    return parse_page("<html><head>%s</head><body>%s%s</body></html>" % (head, body, FILLER), HOME, "homepage")


def contact(body):
    return parse_page("<html><body>%s%s</body></html>" % (body, FILLER), HOME + "contact", "contact")


def on_site(url):
    return url.startswith(HOME)


# --------------------------------------------------------------------- phone


@pytest.mark.parametrize(
    "href, expected",
    [
        ("tel:+17135550123", "(713) 555-0123"),
        ("tel:713-555-0123", "(713) 555-0123"),
        ("tel:(713)%20555-0123", "(713) 555-0123"),
        ("tel:1.800.555.0199", "(800) 555-0199"),
        ("tel:+1-713-555-0123;ext=12", "(713) 555-0123"),
        ("tel:5550123", ""),  # no area code
        ("tel:+441632960000", ""),  # not a US number
        ("tel:1135550123", ""),  # area codes never start with 1
    ],
)
def test_phone_from_tel_link(href, expected):
    assert phone_from_tel_link(href) == expected


def test_phones_written_on_the_page():
    text = "Call (713) 555-0123 or 281.555.0199\nToll free 1-800-555-0100\nFax: (713) 555-0124"
    assert phones_in_text(text) == ["(713) 555-0123", "(281) 555-0199", "(800) 555-0100"]


@pytest.mark.parametrize(
    "text",
    [
        "TX License M-40123, est. 2004",
        "Order #7135550123",  # no separators: could be anything
        "Zip 77002-1234",
        "Serving 713-555 area",
        "Fax 713-555-0124",
    ],
)
def test_things_that_are_not_phone_numbers(text):
    assert phones_in_text(text) == []


def test_find_phone_prefers_tap_to_call_and_says_where():
    signal, number = find_phone([home('<p>Office 281-555-0100</p><a href="tel:7135550123">Call us</a>')])
    assert (signal.value, number) == (True, "(713) 555-0123")
    assert signal.detail == "tap-to-call link on the homepage"


def test_find_phone_on_the_contact_page_only():
    signal, number = find_phone([home("<p>Welcome</p>"), contact("<p>Phone: (713) 555-0123</p>")])
    assert (signal.value, number) == (True, "(713) 555-0123")
    assert "contact page" in signal.detail


def test_no_phone():
    signal, number = find_phone([home("<p>Welcome</p>")])
    assert (signal.value, number) == (False, "")


def test_fax_only_tel_link_is_ignored():
    signal, _ = find_phone([home('<a href="tel:7135550124">Fax: 713-555-0124</a>')])
    assert signal.value is False


# --------------------------------------------------------------------- forms


def fields(html):
    return parse_page("<form>%s</form>" % html, HOME).forms[0]


@pytest.mark.parametrize(
    "html, kind",
    [
        ('<input name="name"><input type="email" name="email"><textarea name="message"></textarea>', "contact"),
        ('<input name="your-name"><input type="tel" name="phone"><button>Call me back</button>', "contact"),
        ('<input placeholder="Full name"><input placeholder="Email address"><select name="service"></select>', "contact"),
        ('<input type="search" name="q">', "search"),
        ('<input name="s" placeholder="Search...">', "search"),
        ('<input name="user"><input type="password" name="pass">', "login"),
        ('<input type="email" name="EMAIL"><input type="submit" value="Subscribe">', "newsletter"),
        ('<input name="FNAME"><input type="email" name="EMAIL"><button>Sign up</button>', "newsletter"),
        ('<input type="email" name="email">', "newsletter"),
        ('<input name="zip" placeholder="Zip code"><button>Check</button>', "other"),
    ],
)
def test_classify_form(html, kind):
    form = fields(html)
    assert classify_form(form.fields, form.hint, form.action, form.buttons) == kind


def test_comment_form_is_not_a_contact_form():
    form = parse_page(
        '<form id="commentform" action="/wp-comments-post.php"><input name="author"><input name="email">'
        "<textarea name=comment></textarea></form>",
        HOME,
    ).forms[0]
    assert classify_form(form.fields, form.hint, form.action) == "comment"


def test_contact_form_found_on_contact_page():
    pages = [home("<p>Hi</p>"), contact('<form><input name="name"><input type="email" name="e"><textarea></textarea></form>')]
    signal = find_contact_form(pages)
    assert signal.value is True and signal.detail == "contact form on the contact page"


def test_contact_form_drawn_without_a_form_tag():
    page = contact('<div><input aria-label="Name"><input aria-label="Email"><textarea></textarea><button>Send</button></div>')
    assert find_contact_form([page]).value is True


def test_contact_form_from_a_form_service_or_builder():
    jotform = contact('<iframe src="https://form.jotform.com/2312345"></iframe>')
    assert find_contact_form([jotform]).detail == "JotForm form on the contact page"
    squarespace = contact('<div class="sqs-block form-block sqs-block-form" data-block-json="{}"></div>')
    assert find_contact_form([squarespace]).detail == "Squarespace form on the contact page"


def test_only_search_and_newsletter_forms_means_no_contact_form():
    page = home(
        '<form role="search"><input type="search" name="s"></form>'
        '<form class="newsletter"><input type="email" name="email"><button>Subscribe</button></form>'
    )
    assert find_contact_form([page]).value is False


# --------------------------------------------------------------------- booking


def test_url_matches_host_and_path():
    assert url_matches("https://book.housecallpro.com/book/joes", "housecallpro.com")
    assert url_matches("https://clienthub.getjobber.com/booking/abc/", "getjobber.com/booking")
    assert not url_matches("https://clienthub.getjobber.com/client_hubs/abc/login", "getjobber.com/booking")
    assert not url_matches("https://notcalendly.com/x", "calendly.com")
    assert not url_matches("not a url", "calendly.com")


@pytest.mark.parametrize(
    "body, expected",
    [
        ('<a href="https://book.housecallpro.com/book/joes">Get started</a>', "Housecall Pro booking on the homepage"),
        ('<script src="https://static.servicetitan.com/webscheduler/shim.js"></script>', "ServiceTitan booking on the homepage"),
        ('<iframe src="https://calendly.com/joes/visit"></iframe>', "Calendly booking on the homepage"),
        ('<a href="/schedule">Book Online</a>', '"Book Online" button on the homepage'),
        ('<button>Schedule Service</button>', '"Schedule Service" button on the homepage'),
        ("<p>You can book online any time.</p>", 'says "You can book online any time." on the homepage'),
    ],
)
def test_online_booking(body, expected):
    signal = find_online_booking([home(body)])
    assert (signal.value, signal.detail) == (True, expected)


@pytest.mark.parametrize(
    "body",
    [
        '<a href="tel:7135550123">Call to book now</a>',
        '<a href="/contact">Request service</a>',
        '<a href="/quote">Get a free estimate</a>',
        "<p>Call us to book your appointment.</p>",
    ],
)
def test_not_online_booking(body):
    assert find_online_booking([home(body)]).value is False


# --------------------------------------------------------------------- chat


def test_chat_widget_from_script_address():
    page = home("", head='<script src="https://widget.intercom.io/widget/abc"></script>')
    assert find_chat_widget([page]).detail == "Intercom chat on the homepage"


def test_chat_widget_loaded_by_a_snippet():
    page = home('<script>(function(){var s=document.createElement("script");s.src="https://cdn.livechatinc.com/tracking.js";})();</script>')
    assert find_chat_widget([page]).detail == "LiveChat chat on the homepage"


def test_no_chat_widget():
    page = home('<script src="https://www.googletagmanager.com/gtag/js?id=G-1"></script><p>Chat with us by phone!</p>')
    assert find_chat_widget([page]).value is False


# --------------------------------------------------------------------- claims


@pytest.mark.parametrize(
    "text",
    [
        "24/7 Emergency Service",
        "Open 24 / 7 / 365",
        "Available 24x7",
        "We're here 24 hours a day, 7 days a week",
        "24-hour emergency plumber",
        "Open 24 hours",
        "Round-the-clock service",
        "We answer day or night",
        "After-hours calls welcome",
        "Nights and weekends at no extra charge",
        "Evening & weekend appointments",
        "Weekends and holidays too",
    ],
)
def test_after_hours_claims(text):
    signal = find_after_hours([home("<p>%s</p>" % text)])
    assert signal.value is True
    assert signal.detail.startswith('says "')


@pytest.mark.parametrize(
    "text",
    [
        "We respond within 24 hours.",
        "Guaranteed 24-hour response time.",
        "Authorized Day & Night dealer.",  # an HVAC brand
        "Pay your bill online 24/7.",
        "Book online 24/7.",
        "Call 713-524-7000",  # "24-7" inside a phone number
        "Open Monday to Friday, 8 to 5.",
    ],
)
def test_not_after_hours_claims(text):
    assert find_after_hours([home("<p>%s</p>" % text)]).value is False


def test_emergency_service():
    assert find_emergency_service([home("<p>Emergency repairs, fast.</p>")]).value is True
    assert find_emergency_service([home("<p>Non-emergency requests are answered next day.</p>")]).value is False
    assert find_emergency_service([home("<p>If you smell gas, leave and call 911 - it's an emergency.</p>")]).value is False


def test_answering_service():
    assert find_answering_service([home("<p>A real person answers every call.</p>")]).value is True
    assert find_answering_service([home("<p>Call us today.</p>")]).value is False


# --------------------------------------------------------------------- reviews


@pytest.mark.parametrize(
    "link, expected",
    [
        ('<a href="https://search.google.com/local/writereview?placeid=abc">Review us</a>', "Google reviews"),
        ('<a href="https://g.page/r/abc/review">Google</a>', "Google reviews"),
        ('<a href="https://www.google.com/search?q=joes#lrd=0x1,1">See us on Google</a>', "Google reviews"),
        ('<a href="https://www.yelp.com/biz/joes-plumbing-houston">Yelp</a>', "Yelp"),
        ('<a href="https://www.facebook.com/joes/reviews">Facebook</a>', "Facebook reviews"),
        ('<a href="https://www.bbb.org/us/tx/houston/profile/plumber/joes">BBB A+</a>', "BBB"),
        ('<a href="/testimonials">What people say</a>', 'a "Reviews" page on their site'),
        ('<a href="/kind-words">Reviews</a>', 'a "Reviews" page on their site'),
    ],
)
def test_reviews_links(link, expected):
    signal = find_reviews_link([home(link)], on_site)
    assert (signal.value, signal.detail) == (True, "link to %s on the homepage" % expected)


@pytest.mark.parametrize(
    "link",
    [
        '<a href="https://www.google.com/maps/dir//joes">Directions</a>',
        '<a href="https://www.facebook.com/joes"><img alt="Facebook"></a>',
        '<a href="https://www.yelp.com/search?find_desc=plumber">Yelp</a>',
        '<a href="/services">Services</a>',
    ],
)
def test_not_reviews_links(link):
    assert find_reviews_link([home(link)], on_site).value is False


def test_reviews_widget():
    page = home('<script src="https://cdn.trustindex.io/loader.js?123"></script>')
    assert find_reviews_link([page], on_site).detail == "shows reviews (Trustindex) on the homepage"


# --------------------------------------------------------------------- pages that need JavaScript


def test_javascript_only_page_gives_unknown_not_no():
    page = parse_page(
        '<html><head><title>Brightside</title></head><body><div id="root"></div>'
        '<script src="/main.js"></script><script src="//code.tidio.co/abc.js"></script></body></html>',
        HOME,
        "homepage",
    )
    signals = detect_signals([page], on_site)
    assert signals["chat_widget"].value is True  # seen in the page source
    for name in ("phone_shown", "contact_form", "online_booking", "after_hours", "emergency_service", "reviews_link"):
        assert signals[name].value is None, name
        assert "JavaScript" in signals[name].detail


def test_detect_signals_returns_every_field():
    signals = detect_signals([home('<a href="tel:7135550123">Call</a>')], on_site)
    assert signals["phone"] == "(713) 555-0123"
    assert set(signals) == {
        "phone_shown",
        "phone",
        "contact_form",
        "online_booking",
        "chat_widget",
        "answering_service",
        "after_hours",
        "emergency_service",
        "reviews_link",
    }
