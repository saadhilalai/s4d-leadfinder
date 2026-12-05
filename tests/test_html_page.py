"""Reading HTML: visible text, links, forms, scripts and hidden emails."""

from leadfinder.html_page import clean_text, decode_cloudflare_email, parse_page

URL = "https://joes.test/services/"


def page(body, head=""):
    return parse_page("<html><head>%s</head><body>%s</body></html>" % (head, body), URL)


def test_visible_text_leaves_out_code_and_hidden_templates():
    p = page(
        "<p>Hello</p><script>var x = 'secret';</script><style>.a{}</style>"
        "<noscript>Turn on JavaScript</noscript><template><p>later</p></template><p>World</p>"
    )
    assert p.text == "Hello\nWorld"
    assert "secret" in p.inline_script


def test_title_and_description():
    p = page("", head='<title>Joe&#39;s Plumbing</title><meta name="description" content="Fast &amp; friendly">')
    assert p.title == "Joe's Plumbing"
    assert p.description == "Fast & friendly"
    assert p.claim_text.splitlines() == ["Joe's Plumbing", "Fast & friendly"]


def test_blocks_become_lines_and_inline_tags_do_not():
    p = page("<h1>Call <b>now</b></h1><div>Line two<br>Line three</div>")
    assert p.text == "Call now\nLine two\nLine three"


def test_links_are_made_absolute_without_fragments():
    p = page('<a href="/contact#form">Contact</a><a href="../about">About us</a><a href="#top">Top</a>')
    assert [(l.url, l.text) for l in p.links] == [
        ("https://joes.test/contact", "Contact"),
        ("https://joes.test/about", "About us"),
        ("https://joes.test/services/", "Top"),
    ]


def test_base_href_changes_link_targets():
    p = parse_page('<html><head><base href="https://www.joes.test/"></head><body><a href="contact">C</a></body></html>', URL)
    assert p.links[0].url == "https://www.joes.test/contact"


def test_mailto_and_tel_links_are_kept_as_written_and_javascript_links_dropped():
    p = page('<a href="mailto:Joe@Joes.test">Email</a><a href="tel:+17135550123">Call</a><a href="javascript:void(0)">Menu</a>')
    assert [l.url for l in p.links] == ["mailto:Joe@Joes.test", "tel:+17135550123"]


def test_image_descriptions_count_as_link_wording():
    p = page('<a href="https://g.page/r/abc/review"><img src="g.png" alt="Read our Google reviews"></a>')
    assert p.links[0].text == "Read our Google reviews"
    assert "Read our" not in p.text  # alt text is not visible text


def test_aria_label_is_used_for_links_without_words():
    p = page('<a href="/book" aria-label="Book online"><svg><path d="M0"/></svg></a>')
    assert p.links[0].text == "Book online"


def test_forms_fields_and_buttons():
    p = page(
        '<form action="/send" class="Contact-Form"><input name="your-name" placeholder="Name">'
        '<input type="email" name="email"><input type="hidden" name="token">'
        "<textarea name=msg></textarea><button>Send <b>it</b></button></form>"
        '<input type="email" name="newsletter"><button>Subscribe</button>'
    )
    form = p.forms[0]
    assert form.action == "https://joes.test/send"
    assert form.hint.strip() == "contact-form"
    assert [(f.tag, f.type) for f in form.fields] == [
        ("input", "text"),
        ("input", "email"),
        ("input", "hidden"),
        ("textarea", "textarea"),
    ]
    assert "your-name name" in form.fields[0].hint
    assert form.buttons == ["Send it"]
    assert [f.hint.split()[0] for f in p.loose_fields] == ["newsletter"]
    assert p.buttons == ["Subscribe"]


def test_scripts_frames_and_markers():
    p = page(
        '<div class="gform_wrapper" data-widget="chat"><iframe data-src="https://form.jotform.com/1"></iframe></div>'
        "<chat-widget></chat-widget>",
        head='<script src="//code.tidio.co/abc.js"></script>',
    )
    assert p.scripts == ["https://code.tidio.co/abc.js"]
    assert p.frames == ["https://form.jotform.com/1"]
    assert "gform_wrapper" in p.markers and "chat-widget" in p.markers and "data-widget" in p.markers
    assert set(p.embedded_urls) == {"https://code.tidio.co/abc.js", "https://form.jotform.com/1"}


def test_cloudflare_protected_emails_are_unscrambled():
    encoded = "6e" + "".join("%02x" % (ord(c) ^ 0x6E) for c in "help@joes.test")
    p = page('<a href="/cdn-cgi/l/email-protection#%s"><span data-cfemail="%s">[email protected]</span></a>' % (encoded, encoded))
    assert p.protected_emails == ["help@joes.test"]
    assert decode_cloudflare_email("zz") == ""
    assert decode_cloudflare_email("6e") == ""


def test_messy_html_does_not_break_the_reader():
    p = page("<p>Open <b>late<p>Still here</div></span><a href='/x'>unclosed")
    assert "Still here" in p.text
    assert p.links[0].url == "https://joes.test/x"


def test_clean_text_tidies_quotes_dashes_and_spaces():
    assert clean_text("Hi, I’m  Mike — owner​") == "Hi, I'm Mike - owner"
    assert clean_text("a\n\n \n b") == "a\nb"
