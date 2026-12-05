"""Mail server (MX), the combined email check, and the DNS layer."""

from leadfinder.dns_client import CachingResolver, mx_to_tuple, txt_to_text
from leadfinder.emailcheck import check_email
from leadfinder.fixtures import FixtureResolver
from leadfinder.models import DNS_ERROR, DnsAnswer
from leadfinder.mx import check_mx, detect_provider

# --------------------------------------------------------------- MX


def test_mail_server_found_with_provider(dns):
    result = check_mx("allgood.test", dns)
    assert result.status == "found"
    assert result.has_mail_server is True
    assert result.hosts == ["smtp.google.com"]
    assert result.provider == "Google Workspace"


def test_microsoft_provider(dns):
    assert check_mx("ms365.test", dns).provider == "Microsoft 365"


def test_null_mx_means_no_mail_server(dns):
    result = check_mx("nullmx.test", dns)
    assert result.status == "null_mx"
    assert result.has_mail_server is False
    assert result.hosts == []


def test_null_mx_next_to_a_real_one_is_ignored(dns):
    result = check_mx("mixednullmx.test", dns)
    assert result.status == "found"
    assert result.hosts == ["mx1.mixednullmx.test"]
    assert "ignored" in result.detail


def test_no_mx_records(dns):
    result = check_mx("nomx.test", dns)
    assert result.status == "none"
    assert result.has_mail_server is False


def test_domain_that_does_not_exist(dns):
    result = check_mx("gone.test", dns)
    assert result.status == "domain_not_found"
    assert result.has_mail_server is None


def test_failed_lookup_is_unknown(dns):
    result = check_mx("dnsfail.test", dns)
    assert result.status == "error"
    assert result.has_mail_server is None


def test_provider_names():
    assert detect_provider(["aspmx.l.google.com"]) == "Google Workspace"
    assert detect_provider(["joes-com.mail.protection.outlook.com"]) == "Microsoft 365"
    assert detect_provider(["smtp.secureserver.net"]) == "GoDaddy email"
    assert detect_provider(["mail.joes.com"]) == "Other (mail.joes.com)"


# --------------------------------------------------------------- combined check


def test_full_check_of_a_good_domain(dns):
    result = check_email("allgood.test", dns)
    assert result.status == "checked"
    assert result.mx.status == "found"
    assert result.spf.status == "ok"
    assert result.dmarc.status == "on"
    assert result.dkim.status == "found"


def test_missing_domain_stops_early(dns):
    result = check_email("gone.test", dns)
    assert result.status == "domain_not_found"
    assert result.spf is None and result.dmarc is None
    assert "does not exist" in result.notes[0]


def test_all_lookups_failing(dns):
    result = check_email("dnsfail.test", dns)
    assert result.status == "lookup_failed"
    assert result.notes


def test_partial_failure_is_noted():
    resolver = FixtureResolver(
        {
            "partial.test": {"MX": [[1, "smtp.google.com"]], "TXT": ["v=spf1 -all"]},
            "_dmarc.partial.test": "TIMEOUT",
        }
    )
    result = check_email("partial.test", resolver)
    assert result.status == "checked"
    assert result.dmarc.status == "error"
    assert any("fake-email protection" in note for note in result.notes)


def test_custom_selector_list(dns):
    result = check_email("ed25519dkim.test", dns, dkim_selectors=["google"])
    assert result.dkim.status == "not_confirmed"


# --------------------------------------------------------------- DNS layer


def test_txt_pieces_are_joined_without_spaces():
    assert txt_to_text([b"v=spf1 include:_spf.goo", b"gle.com ~all"]) == "v=spf1 include:_spf.google.com ~all"


def test_mx_host_cleanup():
    assert mx_to_tuple(10, "ASPMX.l.Google.com.") == (10, "aspmx.l.google.com")
    assert mx_to_tuple(0, ".") == (0, ".")


def test_dnspython_records_convert_correctly():
    """Uses dnspython's own record objects (no network) to check conversion."""
    import dns.rdata
    import dns.rdataclass
    import dns.rdatatype

    txt = dns.rdata.from_text(dns.rdataclass.IN, dns.rdatatype.TXT, '"v=spf1 include:_spf.goo" "gle.com ~all"')
    assert txt_to_text(txt.strings) == "v=spf1 include:_spf.google.com ~all"
    null_mx = dns.rdata.from_text(dns.rdataclass.IN, dns.rdatatype.MX, "0 .")
    assert mx_to_tuple(null_mx.preference, null_mx.exchange.to_text()) == (0, ".")
    real_mx = dns.rdata.from_text(dns.rdataclass.IN, dns.rdatatype.MX, "10 ASPMX.L.GOOGLE.COM.")
    assert mx_to_tuple(real_mx.preference, real_mx.exchange.to_text()) == (10, "aspmx.l.google.com")


def test_caching_resolver_reuses_answers_but_not_failures():
    calls = []

    class Counting:
        def lookup(self, name, rdtype):
            calls.append((name, rdtype))
            if name == "flaky.test":
                return DnsAnswer(DNS_ERROR, error="timeout")
            return DnsAnswer("ok", ("v=spf1 -all",))

    resolver = CachingResolver(Counting())
    resolver.lookup("_spf.google.com", "TXT")
    resolver.lookup("_SPF.Google.com.", "txt")
    resolver.lookup("flaky.test", "TXT")
    resolver.lookup("flaky.test", "TXT")
    assert calls == [("_spf.google.com", "TXT"), ("flaky.test", "TXT"), ("flaky.test", "TXT")]


def test_fixture_resolver_semantics():
    resolver = FixtureResolver({"// comment": "ignored", "a.test": {"TXT": ["x"]}, "b.test": "SERVFAIL"})
    assert resolver.lookup("a.test", "TXT").records == ("x",)
    assert resolver.lookup("a.test", "MX").status == "noanswer"
    assert resolver.lookup("nothere.test", "TXT").status == "nxdomain"
    assert resolver.lookup("b.test", "TXT").status == "error"
    # A failing domain fails for every name under it, like real DNS.
    assert resolver.lookup("google._domainkey.b.test", "TXT").status == "error"
    assert resolver.lookup("sub.a.test", "TXT").status == "nxdomain"
