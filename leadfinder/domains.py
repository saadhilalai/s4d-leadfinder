"""Website addresses and domains.

This module decides three things about a web address:

* whether it is a directory, map or social site that the tool must
  never visit (Google Maps, Yelp, Facebook...);
* whether it is a page on a shared website builder address
  (example.wixsite.com), where the business has no domain of its own;
* which domain the business's email would use (www.joes.com -> joes.com).
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from typing import Iterable, Optional
from urllib.parse import urlsplit, urlunsplit

# Directories, maps, review and social sites. The tool never visits these:
# not when a CSV row gives one as the "website", and not when a business's
# site redirects to one. Subdomains are included (m.yelp.com, maps.google.com).
DIRECTORY_DOMAINS = frozenset(
    {
        # Google (Maps, Business Profile, short links)
        "g.page",
        "g.co",
        "goo.gl",
        "business.site",  # old Google Business Profile sites, now part of Maps
        # Review and lead directories
        "yelp.com",
        "angi.com",
        "angieslist.com",
        "homeadvisor.com",
        "thumbtack.com",
        "houzz.com",
        "bbb.org",
        "yellowpages.com",
        "yp.com",
        "superpages.com",
        "manta.com",
        "mapquest.com",
        "foursquare.com",
        "porch.com",
        "bark.com",
        "buildzoom.com",
        "expertise.com",
        "chamberofcommerce.com",
        "citysearch.com",
        "merchantcircle.com",
        "local.com",
        "hotfrog.com",
        "birdeye.com",
        "alignable.com",
        "networx.com",
        "craigslist.org",
        "groupon.com",
        "tripadvisor.com",
        "trustpilot.com",
        "dexknows.com",
        "showmelocal.com",
        "brownbook.net",
        "ezlocal.com",
        "n49.com",
        "fixr.com",
        "homeguide.com",
        "taskrabbit.com",
        "nextdoor.com",
        "zillow.com",
        "realtor.com",
        # Social networks and link pages
        "facebook.com",
        "fb.com",
        "fb.me",
        "instagram.com",
        "twitter.com",
        "x.com",
        "linkedin.com",
        "tiktok.com",
        "youtube.com",
        "youtu.be",
        "pinterest.com",
        "linktr.ee",
        # Maps from other companies
        "bing.com",
        "maps.apple.com",
        "yahoo.com",
    }
)

# Brands with many country domains (google.co.uk, yelp.ca ...). A domain
# whose name part is one of these is treated as a directory.
DIRECTORY_BRANDS = frozenset({"google", "yelp", "facebook", "bing"})

# Website builders that give a business a page on a shared address. The
# tool may read the business's own page there (it is their website), but
# there is no domain of their own to check email for.
WEBSITE_BUILDERS = {
    "sites.google.com": "Google Sites",
    "wixsite.com": "Wix",
    "editorx.io": "Wix",
    "wixstudio.io": "Wix",
    "square.site": "Square",
    "godaddysites.com": "GoDaddy",
    "weebly.com": "Weebly",
    "weeblysite.com": "Weebly",
    "wordpress.com": "WordPress.com",
    "blogspot.com": "Blogger",
    "webflow.io": "Webflow",
    "carrd.co": "Carrd",
    "mystrikingly.com": "Strikingly",
    "strikingly.com": "Strikingly",
    "jimdosite.com": "Jimdo",
    "jimdofree.com": "Jimdo",
    "site123.me": "SITE123",
    "squarespace.com": "Squarespace",
    "myshopify.com": "Shopify",
    "yolasite.com": "Yola",
    "homestead.com": "Homestead",
    "webs.com": "Webs",
    "github.io": "GitHub Pages",
    "netlify.app": "Netlify",
    "vercel.app": "Vercel",
    "pages.dev": "Cloudflare Pages",
    "web.app": "Firebase",
    "firebaseapp.com": "Firebase",
    "framer.website": "Framer",
    "durable.co": "Durable",
}

# Free email providers. An address at one of these is a personal mailbox,
# not an address on the business's own domain.
FREE_EMAIL_DOMAINS = frozenset(
    {
        "gmail.com",
        "googlemail.com",
        "yahoo.com",
        "ymail.com",
        "rocketmail.com",
        "hotmail.com",
        "outlook.com",
        "live.com",
        "msn.com",
        "aol.com",
        "icloud.com",
        "me.com",
        "mac.com",
        "att.net",
        "sbcglobal.net",
        "bellsouth.net",
        "comcast.net",
        "verizon.net",
        "cox.net",
        "charter.net",
        "earthlink.net",
        "protonmail.com",
        "proton.me",
        "gmx.com",
        "mail.com",
        "zoho.com",
        "yandex.com",
        "windstream.net",
        "frontier.com",
        "suddenlink.net",
        "optonline.net",
        "juno.com",
        "netzero.net",
    }
)

_US_STATES = (
    "al ak az ar ca co ct de dc fl ga hi id il in ia ks ky la me md ma mi mn ms"
    " mo mt ne nv nh nj nm ny nc nd oh ok or pa ri sc sd tn tx ut vt va wa wv"
    " wi wy"
).split()

# Two-part endings under which businesses register their names, so the
# registered domain has three parts (joes.co.uk, joes.tx.us).
MULTI_LABEL_SUFFIXES = frozenset(
    {
        "co.uk",
        "org.uk",
        "me.uk",
        "ltd.uk",
        "plc.uk",
        "net.uk",
        "com.au",
        "net.au",
        "org.au",
        "co.nz",
        "org.nz",
        "net.nz",
        "com.mx",
        "org.mx",
        "net.mx",
        "co.za",
        "co.in",
        "co.jp",
        "co.kr",
        "co.il",
        "com.br",
        "com.ar",
        "com.co",
        "com.pe",
        "com.ve",
        "com.cn",
        "com.hk",
        "com.sg",
        "com.tw",
        "com.tr",
        "com.ph",
        "com.my",
        "com.pk",
        "com.ng",
    }
    | {state + ".us" for state in _US_STATES}
)

_PLACEHOLDER_WEBSITES = frozenset(
    {"", "n/a", "na", "none", "-", "--", "no", "no website", "null", "tbd", "?", "x", "0"}
)
_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.\-]*://", re.IGNORECASE)


@dataclass(frozen=True)
class HostKind:
    """What kind of site a host name belongs to.

    kind: "own" (the business's own domain), "builder" (a shared website
    builder address) or "directory" (never visited).
    """

    kind: str
    platform: str = ""


def normalize_website(raw: str) -> Optional[str]:
    """Turn whatever is in the CSV's website cell into a full web address.

    Returns None when the cell holds no usable address ("n/a", blank, an
    email address...). Adds https:// when no scheme is given and lowers
    the host name; keeps the path, so a location page such as
    joes.com/houston is used as given.
    """
    value = (raw or "").strip().strip("\"'").strip()
    if value.lower() in _PLACEHOLDER_WEBSITES:
        return None
    pieces = value.split()
    if not pieces:
        return None
    value = pieces[0]  # "joes.com (old site)" -> "joes.com"
    if "@" in value and "/" not in value:
        return None  # an email address, not a website
    if not _SCHEME_RE.match(value):
        value = "https://" + value.lstrip("/")
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https"):
        return None
    host = (parts.hostname or "").rstrip(".")
    if not host or "." not in host:
        return None
    try:
        host = host.encode("idna").decode("ascii").lower()
    except UnicodeError:
        return None
    netloc = host if port in (None, 80, 443) else "%s:%d" % (host, port)
    return urlunsplit((parts.scheme.lower(), netloc, parts.path or "/", parts.query, ""))


def has_explicit_scheme(raw: str) -> bool:
    """True when the CSV cell starts with http:// or https://."""
    return bool(_SCHEME_RE.match((raw or "").strip().strip("\"'").strip()))


def host_of(url: str) -> str:
    """Lower-case host name of a URL, without port or trailing dot."""
    try:
        return (urlsplit(url).hostname or "").rstrip(".").lower()
    except ValueError:
        return ""


def is_ip_address(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip("[]"))
        return True
    except ValueError:
        return False


def registrable_domain(host: str) -> str:
    """The domain a business registered: www.joes.com -> joes.com.

    Handles common two-part endings (joes.co.uk, joes.tx.us). IP
    addresses are returned unchanged.
    """
    host = host.strip().rstrip(".").lower()
    if is_ip_address(host):
        return host
    labels = [label for label in host.split(".") if label]
    if len(labels) <= 2:
        return ".".join(labels)
    if ".".join(labels[-2:]) in MULTI_LABEL_SUFFIXES:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def host_matches(host: str, domains: Iterable[str]) -> bool:
    """True when host is one of the domains or a subdomain of one."""
    host = host.strip().rstrip(".").lower()
    for domain in domains:
        domain = domain.strip().rstrip(".").lower()
        if domain and (host == domain or host.endswith("." + domain)):
            return True
    return False


def classify_host(host: str, extra_never_visit: Iterable[str] = ()) -> HostKind:
    """Say whether a host is a directory, a website builder or their own."""
    host = host.strip().rstrip(".").lower()
    if host_matches(host, ["sites.google.com"]):
        return HostKind("builder", WEBSITE_BUILDERS["sites.google.com"])
    brand = registrable_domain(host).split(".")[0]
    if (
        host_matches(host, DIRECTORY_DOMAINS)
        or host_matches(host, extra_never_visit)
        or brand in DIRECTORY_BRANDS
    ):
        return HostKind("directory")
    for domain, platform in WEBSITE_BUILDERS.items():
        if host_matches(host, [domain]):
            return HostKind("builder", platform)
    return HostKind("own")


def is_free_email_domain(domain: str) -> bool:
    return domain.strip().lower() in FREE_EMAIL_DOMAINS


def site_scope(url: str) -> str:
    """A key that is the same for every page of one business's site.

    On their own domain the whole domain counts (www.joes.com and
    joes.com are one site). On a shared builder address only their own
    subdomain counts, because other.wixsite.com is someone else's site.
    On Google Sites the site is a path: sites.google.com/view/joes.
    """
    host = host_of(url)
    kind = classify_host(host)
    if kind.kind != "builder":
        return registrable_domain(host)
    if host_matches(host, ["sites.google.com"]):
        segments = [s for s in urlsplit(url).path.split("/") if s]
        return "sites.google.com/" + "/".join(segments[:2]).lower()
    return host[4:] if host.startswith("www.") else host


def in_scope(url: str, scope: str) -> bool:
    """True when url belongs to the site identified by scope."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if parts.scheme not in ("http", "https"):
        return False
    if scope.startswith("sites.google.com/"):
        host = host_of(url)
        path = parts.path.lower().strip("/")
        prefix = scope[len("sites.google.com/") :]
        return host == "sites.google.com" and (path == prefix or path.startswith(prefix + "/"))
    return site_scope(url) == scope
