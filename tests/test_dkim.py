"""Email signature (DKIM): found only when p= holds a real key."""

import base64

from leadfinder.dkim import DEFAULT_SELECTORS, check_dkim, key_state

REAL_RSA = base64.b64encode(bytes([0x30, 0x81, 0x9F]) + bytes(159)).decode()  # DER-shaped, 162 bytes


def test_selectors_are_the_agreed_list():
    assert DEFAULT_SELECTORS == ("google", "selector1", "selector2", "default", "k1", "s1", "s2", "mail", "dkim")


def test_key_states():
    assert key_state("v=DKIM1; k=rsa; p=" + REAL_RSA) == "real"
    assert key_state("k=rsa; p=" + REAL_RSA) == "real"  # v= is optional
    assert key_state("v=DKIM1; k=rsa; p=") == "empty"
    assert key_state("v=DKIM1; p= ") == "empty"
    assert key_state("v=DKIM1; k=rsa; p=abc") == "none"  # too short to be a key
    assert key_state("v=DKIM1; p=YOUR_PUBLIC_KEY_HERE") == "none"  # not base64
    assert key_state("v=DKIM1; k=rsa") == "none"  # no p= at all
    assert key_state("v=spf1 include:_spf.google.com ~all") == "none"  # not DKIM
    assert key_state("v=DKIM2; p=" + REAL_RSA) == "none"


def test_key_with_spaces_inside_is_still_a_key():
    spaced = REAL_RSA[:40] + " " + REAL_RSA[40:]
    assert key_state("v=DKIM1; p=" + spaced) == "real"


def test_ed25519_key_must_be_32_bytes():
    good = base64.b64encode(bytes(range(32))).decode()
    assert key_state("v=DKIM1; k=ed25519; p=" + good) == "real"
    assert key_state("v=DKIM1; k=ed25519; p=" + good.rstrip("=")) == "real"  # missing padding
    assert key_state("v=DKIM1; k=ed25519; p=" + REAL_RSA) == "none"


# --------------------------------------------------------------- with saved DNS answers


def test_found_at_google_selector(dns):
    result = check_dkim("allgood.test", dns)
    assert result.status == "found"
    assert result.selectors == ["google"]


def test_found_at_selector1(dns):
    result = check_dkim("ms365.test", dns)
    assert result.status == "found"
    assert result.selectors == ["selector1"]


def test_empty_key_is_not_found(dns):
    result = check_dkim("emptydkim.test", dns)
    assert result.status == "not_confirmed"
    assert result.selectors == []
    assert "Empty key" in result.detail


def test_junk_key_is_not_found(dns):
    assert check_dkim("garbagedkim.test", dns).status == "not_confirmed"


def test_ed25519_key_is_found(dns):
    result = check_dkim("ed25519dkim.test", dns)
    assert result.status == "found"
    assert result.selectors == ["s1"]


def test_key_published_in_pieces_is_found(dns):
    assert check_dkim("splittxt.test", dns).status == "found"


def test_no_key_is_not_confirmed_and_not_a_problem(dns):
    result = check_dkim("nodmarc.test", dns)
    assert result.status == "not_confirmed"
    assert "not a problem" in result.detail


def test_every_selector_is_tried(dns):
    check_dkim("nodmarc.test", dns)
    asked = [name for name, rdtype in dns.queries]
    for selector in DEFAULT_SELECTORS:
        assert "%s._domainkey.nodmarc.test" % selector in asked


def test_failed_lookups_are_not_confirmed(dns):
    result = check_dkim("dnsfail.test", dns)
    assert result.status == "not_confirmed"
    assert "lookups failed" in result.detail
