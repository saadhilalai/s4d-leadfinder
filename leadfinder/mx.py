"""Mail server (MX) check.

Finds where a domain receives its email. A "null MX" record (RFC 7505,
a single record pointing at ".") means "this domain takes no email"; it
is ignored when deciding whether the domain has a mail server.
"""

from __future__ import annotations

from typing import List, Tuple

from .dns_client import Resolver
from .domains import host_matches
from .models import DNS_ERROR, DNS_NXDOMAIN, DNS_OK, MxResult

# Mail server host endings -> who runs the email. Checked in order.
PROVIDERS: Tuple[Tuple[str, str], ...] = (
    ("google.com", "Google Workspace"),
    ("googlemail.com", "Google Workspace"),
    ("outlook.com", "Microsoft 365"),
    ("secureserver.net", "GoDaddy email"),
    ("zoho.com", "Zoho Mail"),
    ("zoho.eu", "Zoho Mail"),
    ("zohomail.com", "Zoho Mail"),
    ("emailsrvr.com", "Rackspace Email"),
    ("yahoodns.net", "Yahoo"),
    ("icloud.com", "iCloud Mail"),
    ("messagingengine.com", "Fastmail"),
    ("protonmail.ch", "Proton Mail"),
    ("pphosted.com", "Proofpoint"),
    ("ppe-hosted.com", "Proofpoint Essentials"),
    ("mimecast.com", "Mimecast"),
    ("barracudanetworks.com", "Barracuda"),
    ("ionos.com", "IONOS"),
    ("1and1.com", "IONOS"),
    ("perfora.net", "IONOS"),
    ("privateemail.com", "Namecheap Private Email"),
    ("registrar-servers.com", "Namecheap email forwarding"),
    ("titan.email", "Titan Mail"),
    ("mx.cloudflare.net", "Cloudflare Email Routing"),
    ("improvmx.com", "ImprovMX forwarding"),
    ("forwardemail.net", "Forward Email"),
    ("hostinger.com", "Hostinger"),
    ("mailspamprotection.com", "SiteGround"),
    ("ovh.net", "OVH"),
)


def detect_provider(hosts: List[str]) -> str:
    """Name the email provider from the mail server host names."""
    for host in hosts:
        for ending, provider in PROVIDERS:
            if host_matches(host, [ending]):
                return provider
    return "Other (%s)" % hosts[0] if hosts else ""


def check_mx(domain: str, resolver: Resolver) -> MxResult:
    answer = resolver.lookup(domain, "MX")
    if answer.status == DNS_ERROR:
        return MxResult("error", detail="Couldn't look up mail servers: %s" % answer.error)
    if answer.status == DNS_NXDOMAIN:
        return MxResult("domain_not_found", detail="%s does not exist in DNS." % domain)

    records = list(answer.records) if answer.status == DNS_OK else []
    real = sorted((pref, host) for pref, host in records if host != ".")
    null = [record for record in records if record[1] == "."]

    if real:
        hosts = []
        for _, host in real:
            if host not in hosts:
                hosts.append(host)
        detail = "Mail goes to %s" % hosts[0]
        if null:
            detail += " (a 'takes no email' record is also listed and was ignored)"
        return MxResult("found", hosts=hosts, provider=detect_provider(hosts), detail=detail)
    if null:
        return MxResult("null_mx", detail="The domain says it takes no email (null MX).")
    return MxResult("none", detail="No mail server listed.")
