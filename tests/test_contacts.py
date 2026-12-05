"""Published email addresses and the owner's first name."""

import pytest

from leadfinder.contacts import (
    emails_in_mailto,
    emails_in_text,
    find_owner_first_name,
    find_public_emails,
    is_publishable_email,
)
from leadfinder.html_page import parse_page


def page(body, kind="homepage", url="https://joes.test/"):
    return parse_page("<html><body>%s</body></html>" % body, url, kind)


# --------------------------------------------------------------------- emails


def test_mailto_links():
    assert emails_in_mailto("mailto:Info@Joes.test?subject=Hi%20there") == ["info@joes.test"]
    assert emails_in_mailto("mailto:a@joes.test,%20b@joes.test") == ["a@joes.test", "b@joes.test"]
    assert emails_in_mailto("mailto:") == []


def test_emails_written_on_the_page():
    text = "Write to office@joes.test.\nOr JOE.SMITH+quotes@gmail.com"
    assert emails_in_text(text) == ["office@joes.test", "joe.smith+quotes@gmail.com"]


def test_addresses_written_out_to_avoid_robots():
    assert emails_in_text("kevin [at] pools [dot] test") == ["kevin@pools.test"]
    assert emails_in_text("info(at)joes.test") == ["info@joes.test"]
    assert emails_in_text("Meet us (at) the. Next door") == []


def test_web_designer_credit_is_not_the_business_email():
    assert emails_in_text("Website by Bright Pixel - hello@brightpixel.test") == []


@pytest.mark.parametrize(
    "address, ok",
    [
        ("info@joes.test", True),
        ("joes.plumbing@gmail.com", True),
        ("logo@2x.png", False),
        ("you@example.com", False),
        ("name@joes.test", False),
        ("noreply@joes.test", False),
        ("do-not-reply@joes.test", False),
        ("abc123@sentry.io", False),
        ("a..b@joes.test", False),
        ("not-an-email", False),
    ],
)
def test_is_publishable_email(address, ok):
    assert is_publishable_email(address) is ok


def test_own_domain_first_then_free_mailbox_then_others():
    pages = [
        page("<p>Partners: sales@supplier.test</p><p>joesplumbing@gmail.com</p>"),
        page('<a href="mailto:billing@joes.test">Billing</a> <a href="mailto:mike@joes.test">Mike</a>', "contact"),
    ]
    found = find_public_emails(pages, "joes.test")
    assert found.best == "mike@joes.test"  # own domain, and not a back-office address
    assert found.others == ["billing@joes.test", "joesplumbing@gmail.com", "sales@supplier.test"]
    assert found.where == "the contact page"


def test_cloudflare_protected_email_counts_as_published():
    encoded = "6e" + "".join("%02x" % (ord(c) ^ 0x6E) for c in "help@joes.test")
    found = find_public_emails([page('<span data-cfemail="%s">[email protected]</span>' % encoded)], "joes.test")
    assert found.best == "help@joes.test"


def test_note_when_the_only_address_is_on_another_domain():
    found = find_public_emails([page("<p>Email info@joes-old.test</p>")], "joes.test")
    assert found.best == "info@joes-old.test"
    assert "not on their website's domain" in found.notes[0]


def test_email_is_never_guessed_or_built():
    # The owner and the domain are known, but no address is published:
    # the tool must not come up with mike@joes.test or info@joes.test.
    pages = [
        page("<p>Hi, I'm Mike, owner of Joe's Plumbing.</p>"),
        page('<form><input name="name"><input type="email" placeholder="you@example.com"><textarea></textarea></form>', "contact"),
    ]
    found = find_public_emails(pages, "joes.test")
    assert found.best == "" and found.others == []


def test_addresses_only_in_scripts_or_hidden_code_do_not_count():
    html = (
        '<script>var dsn = "https://abc@o1.ingest.sentry.io/1"; var c = "owner@joes.test";</script>'
        "<!-- old: info@joes.test -->"
        '<input type="hidden" value="sales@joes.test">'
    )
    assert find_public_emails([page(html)], "joes.test").best == ""


# --------------------------------------------------------------------- owner first name

OWNER_CASES = [
    # (page body, business name, expected first name or "")
    ("<p>Hi, I'm Mike, owner of Acme Plumbing.</p>", "Acme Plumbing", "Mike"),
    ("<p>Hi, I&rsquo;m Mike Smith, the proud owner of Acme.</p>", "Acme Plumbing", "Mike"),
    ("<p>My name is Carlos and I'm the owner.</p>", "Acme", "Carlos"),
    ("<p>Hi, I'm Mike! I'm the owner of Acme Plumbing.</p>", "Acme Plumbing", "Mike"),
    ("<p>Hi, I'm Mike. I started Acme Plumbing in 2009.</p>", "Acme Plumbing", "Mike"),
    ("<h3>Mike Smith</h3><p>Owner / Master Plumber</p>", "Acme Plumbing", "Mike"),
    ("<p>Mike Smith, Owner</p>", "Acme", "Mike"),
    ("<p>MIKE SMITH | OWNER</p>", "Acme", "Mike"),
    ('<p>Michael "Mike" Smith - Owner/Operator</p>', "Acme", "Mike"),
    ("<p>Owner: Jos&eacute; Hern&aacute;ndez</p>", "Acme", "José"),
    ("<h2>Meet the Owner</h2><p>Tom Baker has been fixing things since 2001.</p>", "Handyman", "Tom"),
    ("<p>Meet Sarah, the owner of Sparkle Clean.</p>", "Sparkle Clean", "Sarah"),
    ("<p>Locally owned and operated by Dave Wilson.</p>", "Shield Locksmith", "Dave"),
    ("<p>Founded by Kevin Tran in 2015.</p>", "Splitkey Pools", "Kevin"),
    ("<p>Owned by Mike Smith and his son Jake.</p>", "Acme", "Mike"),
    ("<p>Mike Thomas, Owner</p>", "Acme", "Mike"),  # last name that is also a first name
    ("<p>Mike Smith (Founder)</p>", "Acme", "Mike"),
    ("<p>Hi, I'm Mike Smith, owner of Acme Plumbing.</p><p>Mike Smith, Owner</p>", "Acme Plumbing", "Mike"),
    # Not clearly the owner: leave it blank.
    ("<p>Hi, I'm Mike!</p>", "Acme", ""),
    ("<p>Hi, I'm Mike and I started working in HVAC in 1995.</p>", "Acme", ""),
    ("<p>Hi, I'm Mike, your service manager. Our owner John has 30 years of experience.</p>", "Acme", ""),
    ("<p>Hi, I'm Mike and I work with the owner.</p>", "Acme", ""),
    ("<p>The owner's son, Jake, runs the crew.</p>", "Acme", ""),
    ("<p>Meet Our Team</p><p>Mike Smith - Lead Technician</p>", "Acme", ""),
    # Business words, not people.
    ("<p>Owner-operated since 1998.</p>", "Gulf Coast Electric", ""),
    ("<p>Family owned and operated by the Smith family.</p>", "Gulf Coast Electric", ""),
    ("<p>Acme Plumbing - Owner-operated</p>", "Acme Plumbing", ""),
    ("<p>Grant Plumbing, Owner</p>", "Grant Plumbing", ""),
    ("<p>Ben Franklin Plumbing, Owner</p>", "Ben Franklin Plumbing", ""),
    ("<p>Veteran-Owned Business</p>", "Acme", ""),
    ("<p>Owned by Veterans</p>", "Acme", ""),
    ("<p>This is Mike's Plumbing, owned by locals.</p>", "Mike's Plumbing", ""),
    # Customers who own other businesses, in reviews.
    ("<blockquote>Fixed our AC fast!</blockquote><p>- Maria Gonzalez, Owner, Taqueria Lupita</p>", "Bayou Comfort", ""),
    ("<p>Great job! Maria G., Owner</p>", "Bayou Comfort", ""),
    ("<p>Maria Gonzalez, Owner of Taqueria Lupita</p>", "Bayou Comfort", ""),
    ("<p>Business Owner: Maria Gonzalez</p>", "Bayou Comfort", ""),
    ("<p>Hi, I'm Maria and I own Taqueria Lupita. Acme fixed our AC!</p>", "Acme Plumbing", ""),
    ("<p>Lisa Brown, Homeowner</p>", "Acme", ""),
    # A founder from long ago may not run the business today.
    ("<p>Founded by Joe Smith in 1952, we are now three generations strong.</p>", "Acme", ""),
    ("<p>Started by my grandfather, Joe Smith.</p>", "Acme", ""),
]


@pytest.mark.parametrize("body, business, expected", OWNER_CASES)
def test_owner_first_name(body, business, expected):
    found = find_owner_first_name([page(body, "about")], business, this_year=2026)
    assert found.first_name == expected
    if expected:
        assert found.evidence.startswith('The about page says: "')


def test_two_different_owners_means_blank():
    found = find_owner_first_name([page("<p>Mike Smith, Owner</p><p>Sarah Jones, Co-Owner</p>")], "Acme", this_year=2026)
    assert found.first_name == ""
    assert found.ambiguous
    assert "Mike, Sarah" in found.note


def test_owners_named_together_means_blank():
    found = find_owner_first_name([page("<p>Owned by Mike and Sarah Smith.</p>")], "Acme", this_year=2026)
    assert found.first_name == "" and found.ambiguous


def test_same_owner_on_two_pages_is_one_owner():
    pages = [page("<p>Mike Smith, Owner</p>"), page("<p>Hi, I'm Mike, the owner.</p>", "about")]
    assert find_owner_first_name(pages, "Acme", this_year=2026).first_name == "Mike"


def test_nothing_said_about_the_owner():
    assert find_owner_first_name([page("<p>Quality plumbing since 1990.</p>")], "Acme").first_name == ""
