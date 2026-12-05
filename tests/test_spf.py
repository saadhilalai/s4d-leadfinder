"""Approved senders list (SPF): valid, missing or broken."""

import pytest

from leadfinder.spf import (
    MAX_LOOKUPS,
    check_spf,
    is_spf_record,
    is_valid_domain_spec,
    looks_like_spf,
    parse_spf,
)

# --------------------------------------------------------------- recognising


def test_is_spf_record():
    assert is_spf_record("v=spf1 include:_spf.google.com ~all")
    assert is_spf_record("V=SPF1 -all")
    assert is_spf_record("v=spf1")
    assert not is_spf_record("v=spf10 -all")
    assert not is_spf_record("v=spf1include:_spf.google.com ~all")
    assert not is_spf_record(" v=spf1 -all")
    assert not is_spf_record("google-site-verification=abc")


@pytest.mark.parametrize(
    "text",
    ['"v=spf1 include:_spf.google.com ~all"', "spf1 include:_spf.google.com ~all", "v=spf1include:x.com ~all", " v=spf1 -all"],
)
def test_malformed_spf_like_records_are_recognised(text):
    assert looks_like_spf(text)


@pytest.mark.parametrize("text", ["v=spf1 -all", "google-site-verification=abc", "spf2.0/pra include:x.com ~all"])
def test_other_records_are_not_malformed_spf(text):
    assert not looks_like_spf(text)


# --------------------------------------------------------------- syntax


@pytest.mark.parametrize(
    "record",
    [
        "v=spf1 -all",
        "v=spf1 include:_spf.google.com ~all",
        "v=spf1 ip4:192.0.2.1 ip4:192.0.2.0/24 ip6:2001:db8::/32 -all",
        "v=spf1 a mx a:mail.example.com mx:example.com/24 a/24//64 -all",
        "v=spf1 +a -mx ~ptr ?all",
        "v=spf1 redirect=_spf.example.com",
        "v=spf1 exists:%{i}._spf.example.com -all",
        "v=spf1 include:_spf.google.com exp=explain.example.com -all",
        "v=spf1 include:spf.example.com. -all",
        "v=spf1 include:_spf.google.com ra=postmaster -all",
        "V=SPF1 INCLUDE:_SPF.GOOGLE.COM ~ALL",
    ],
)
def test_valid_records(record):
    parsed = parse_spf(record)
    assert parsed.errors == []


@pytest.mark.parametrize(
    "record, suggestion",
    [
        ("v=spf1 inlcude:_spf.google.com ~all", "include"),
        ("v=spf1 incude:_spf.google.com ~all", "include"),
        ("v=spf1 includes:_spf.google.com ~all", "include"),
        ("v=spf1 ipv4:192.0.2.1 -all", "ip4"),
        ("v=spf1 ip:192.0.2.1 -all", "ip4"),
        ("v=spf1 ip:2001:db8::1 -all", "ip6"),
        ("v=spf1 include:_spf.google.com al", "all"),
        ("v=spf1 redirct=_spf.example.com", "redirect"),
    ],
)
def test_typos_are_broken_and_explained(record, suggestion):
    parsed = parse_spf(record)
    assert parsed.typo
    assert len(parsed.errors) == 1
    assert "'%s'" % suggestion in parsed.errors[0]


@pytest.mark.parametrize(
    "record",
    [
        "v=spf1 include -all",  # no domain
        "v=spf1 include: -all",  # empty domain
        "v=spf1 include:localhost -all",  # not a full domain
        "v=spf1 include:bad..example.com -all",
        "v=spf1 ip4:300.1.2.3 -all",
        "v=spf1 ip4:192.0.2.1/33 -all",
        "v=spf1 ip4:192.0.2.1/024 -all",
        "v=spf1 ip6:2001:db8::/129 -all",
        "v=spf1 ip6:not-an-address -all",
        "v=spf1 a:example.com/40 -all",
        "v=spf1 all:example.com",
        "v=spf1 exists -all",
        "v=spf1 include:_spf.google.com v=spf1 include:spf.protection.outlook.com ~all",
        "v=spf1 redirect=a.example.com redirect=b.example.com",
        "v=spf1 include:%{z}.example.com -all",  # unknown macro letter
        "v=spf1 =foo -all",
        "include:_spf.google.com ~all",  # no version
    ],
)
def test_invalid_records_are_broken(record):
    assert parse_spf(record).errors


def test_unknown_modifier_is_only_a_warning():
    parsed = parse_spf("v=spf1 include:_spf.google.com foo=bar ~all")
    assert parsed.errors == []
    assert any("foo" in warning for warning in parsed.warnings)


def test_plus_all_is_flagged_but_not_broken():
    parsed = parse_spf("v=spf1 +all")
    assert parsed.errors == []
    assert any("every server" in warning for warning in parsed.warnings)


def test_entries_after_all_are_flagged():
    parsed = parse_spf("v=spf1 -all include:_spf.google.com")
    assert parsed.errors == []
    assert any("never used" in warning for warning in parsed.warnings)


@pytest.mark.parametrize(
    "spec, valid",
    [
        ("_spf.google.com", True),
        ("spf.protection.outlook.com.", True),
        ("%{i}._spf.example.com", True),
        ("%{d}", True),
        ("%{ir}.%{v}._spf.%{d2}", True),
        ("example", False),
        ("1.2.3.4", False),
        ("", False),
        ("exa mple.com", False),
        ("%{q}.example.com", False),
        ("%", False),
    ],
)
def test_domain_spec(spec, valid):
    assert is_valid_domain_spec(spec) is valid


# --------------------------------------------------------------- with saved DNS answers


def test_valid_record_counts_lookups(dns):
    result = check_spf("allgood.test", dns)
    assert result.status == "ok"
    assert result.record == "v=spf1 include:_spf.google.com ~all"
    assert result.lookups == 4  # the include + Google's three nested includes
    assert not result.allows_anyone


def test_missing_record(dns):
    result = check_spf("nospf.test", dns)
    assert result.status == "missing"


def test_typo_inlcude_is_broken(dns):
    result = check_spf("spftypo.test", dns)
    assert result.status == "broken"
    assert result.problem_kind == "typo"
    assert "inlcude:_spf.google.com" in result.problems[0]


def test_typo_ipv4_is_broken(dns):
    result = check_spf("ipv4typo.test", dns)
    assert result.status == "broken"
    assert result.problem_kind == "typo"


def test_two_records_are_broken(dns):
    result = check_spf("twospf.test", dns)
    assert result.status == "broken"
    assert result.problem_kind == "multiple"
    assert "2 SPF records" in result.problems[0]


def test_bad_ip_is_broken(dns):
    result = check_spf("badip.test", dns)
    assert result.status == "broken"
    assert result.problem_kind == "syntax"


def test_record_in_stray_quotes_is_broken(dns):
    result = check_spf("nearspf.test", dns)
    assert result.status == "broken"
    assert result.problem_kind == "malformed"


def test_too_many_lookups_is_broken(dns):
    result = check_spf("toomany.test", dns)
    assert result.status == "broken"
    assert result.problem_kind == "too_many_lookups"
    assert result.lookups == 11
    assert result.lookups > MAX_LOOKUPS


def test_include_of_domain_without_spf_is_broken(dns):
    result = check_spf("includemissing.test", dns)
    assert result.status == "broken"
    assert result.problem_kind == "include_missing"
    assert "spf.oldprovider.test" in result.problems[0]


def test_include_of_broken_record_is_broken(dns):
    result = check_spf("includebroken.test", dns)
    assert result.status == "broken"
    assert result.problem_kind == "include_broken"


def test_include_loop_is_broken(dns):
    result = check_spf("spfloop.test", dns)
    assert result.status == "broken"
    assert result.problem_kind == "loop"


def test_duplicate_redirect_is_broken(dns):
    result = check_spf("dupredirect.test", dns)
    assert result.status == "broken"


def test_redirect_is_followed(dns):
    result = check_spf("redirectspf.test", dns)
    assert result.status == "ok"
    assert result.lookups == 5  # redirect + include + Google's three


def test_macros_are_counted_but_not_followed(dns):
    result = check_spf("macro.test", dns)
    assert result.status == "ok"
    assert result.lookups == 5


def test_record_published_in_pieces_is_joined(dns):
    result = check_spf("splittxt.test", dns)
    assert result.status == "ok"
    assert result.record == "v=spf1 include:_spf.google.com include:spf.protection.outlook.com ~all"
    assert result.lookups == 6


def test_plus_all_is_valid_but_allows_anyone(dns):
    result = check_spf("plusall.test", dns)
    assert result.status == "ok"
    assert result.allows_anyone


def test_failed_lookup_is_not_called_missing(dns):
    result = check_spf("dnsfail.test", dns)
    assert result.status == "error"
