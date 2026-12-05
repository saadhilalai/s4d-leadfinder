"""Fake-email protection (DMARC): none, watching only, or on."""

import pytest

from leadfinder.dmarc import check_dmarc, evaluate_dmarc


@pytest.mark.parametrize(
    "record, status",
    [
        ("v=DMARC1; p=reject", "on"),
        ("v=DMARC1; p=quarantine", "on"),
        ("v=DMARC1; p=Reject; rua=mailto:d@x.test", "on"),
        ("v=DMARC1;p=quarantine;pct=1", "on"),
        ("v=DMARC1; p=none", "watching"),
        ("v=DMARC1; p=none; rua=mailto:d@x.test", "watching"),
        ("v=DMARC1; p=quarantine; pct=0", "watching"),
        ("v=DMARC1; p=reject; pct=0", "watching"),
        ("v=DMARC1; rua=mailto:d@x.test", "watching"),  # no p=, but reports requested
        ("v=DMARC1", "none"),  # no p= and no report address
        ("v=DMARC1; p=rejected", "none"),
        ("v=DMARC1 p=reject", "none"),  # missing ';'
        ("p=reject; v=DMARC1", "none"),  # v= must come first
        ("v=DMARC2; p=reject", "none"),
    ],
)
def test_evaluate(record, status):
    assert evaluate_dmarc(record).status == status


def test_partial_pct_is_on_and_explained():
    result = evaluate_dmarc("v=DMARC1; p=reject; pct=50")
    assert result.status == "on"
    assert result.pct == 50
    assert "50%" in result.detail


def test_invalid_pct_falls_back_to_100_with_warning():
    result = evaluate_dmarc("v=DMARC1; p=reject; pct=150")
    assert result.status == "on"
    assert result.pct == 100
    assert result.warnings


def test_lower_case_version_is_accepted_with_warning():
    result = evaluate_dmarc("v=dmarc1; p=reject")
    assert result.status == "on"
    assert result.warnings


# --------------------------------------------------------------- with saved DNS answers


@pytest.mark.parametrize(
    "domain, status",
    [
        ("allgood.test", "on"),
        ("quarantine.test", "on"),
        ("pctpartial.test", "on"),
        ("lowercasedmarc.test", "on"),
        ("watching.test", "watching"),
        ("pctzero.test", "watching"),
        ("dmarcrua.test", "watching"),
        ("nodmarc.test", "none"),
        ("dmarcnosemi.test", "none"),
        ("twodmarc.test", "none"),
        ("dmarcbadp.test", "none"),
        ("dnsfail.test", "error"),
    ],
)
def test_saved_domains(dns, domain, status):
    assert check_dmarc(domain, dns).status == status


def test_pct_zero_is_watching_only(dns):
    result = check_dmarc("pctzero.test", dns)
    assert result.status == "watching"
    assert result.policy == "quarantine"
    assert result.pct == 0
    assert "pct=0" in result.detail


def test_two_records_are_ignored(dns):
    result = check_dmarc("twodmarc.test", dns)
    assert result.status == "none"
    assert "2 DMARC records" in result.detail


def test_lookup_reads_the_dmarc_subdomain(dns):
    check_dmarc("nodmarc.test", dns)
    assert ("_dmarc.nodmarc.test", "TXT") in dns.queries
