"""The ground rules, checked on the code itself and on a full demo run.

* The tool never sends email: nothing in it can talk to a mail server.
* Only two files can reach the internet: http_client.py (reads web
  pages, GET only) and dns_client.py (public DNS lookups).
* Only each business's own website is read: robots.txt first, then the
  homepage, contact and about pages. Never Google Maps, Yelp, Facebook
  or any other directory, even when a site links or redirects there.
"""

import ast
from collections import defaultdict
from urllib.parse import urlsplit

import pytest

from leadfinder.config import REPO_DIR, Settings
from leadfinder.domains import classify_host, host_of, normalize_website, registrable_domain
from leadfinder.fetcher import PoliteFetcher
from leadfinder.fixtures import FixtureHttpClient, FixtureResolver
from leadfinder.inputs import read_businesses
from leadfinder.pipeline import LeadChecker, check_all, user_agent

CODE = sorted((REPO_DIR / "leadfinder").glob("*.py"))
NEVER_IMPORTED = {
    "smtplib", "imaplib", "poplib", "email", "ftplib", "telnetlib", "subprocess", "webbrowser",
    "requests", "httpx", "aiohttp", "urllib3", "selenium", "playwright", "smtpd", "aiosmtplib",
}
NETWORK = {"socket", "ssl", "http", "urllib.request", "dns", "asyncio"}
NETWORK_FILES = {"http_client.py", "dns_client.py"}


def imports_of(path):
    """Every module a file imports (relative imports of our own modules left out)."""
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module)
            found.update("%s.%s" % (node.module, alias.name) for alias in node.names)
    return found


def top_names(modules):
    names = set()
    for module in modules:
        parts = module.split(".")
        names.update(".".join(parts[:i]) for i in range(1, len(parts) + 1))
    return names


@pytest.mark.parametrize("path", CODE, ids=lambda path: path.name)
def test_nothing_can_send_email(path):
    assert not top_names(imports_of(path)) & NEVER_IMPORTED
    text = path.read_text(encoding="utf-8")
    for word in ("smtplib", "sendmail", "SMTP(", "send_message", "starttls"):
        assert word not in text, "%s mentions %s" % (path.name, word)


@pytest.mark.parametrize("path", CODE, ids=lambda path: path.name)
def test_only_two_files_can_reach_the_internet(path):
    if path.name not in NETWORK_FILES:
        assert not top_names(imports_of(path)) & NETWORK, "%s must not use the network" % path.name


def test_web_pages_are_only_ever_read_never_sent_to():
    tree = ast.parse((REPO_DIR / "leadfinder" / "http_client.py").read_text(encoding="utf-8"))
    requests = [node for node in ast.walk(tree)
                if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "Request"]
    assert requests, "the request should be built in http_client.py"
    for request in requests:
        assert len(request.args) == 1  # just the address: no data to send
        assert not {keyword.arg for keyword in request.keywords} & {"data", "method"}  # so always GET


# ------------------------------------------------------------ what a full demo run touches


@pytest.fixture(scope="module")
def demo_run():
    fixtures = REPO_DIR / "tests" / "fixtures"
    client = FixtureHttpClient.from_manifest(fixtures / "web" / "manifest.json")
    resolver = FixtureResolver.from_dir(fixtures / "dns")
    fetcher = PoliteFetcher(client, user_agent(), min_delay=0.0, never_visit=Settings().never_visit)
    businesses = read_businesses(REPO_DIR / "examples" / "sample-businesses.csv").businesses
    leads = list(check_all(businesses, LeadChecker(fetcher, resolver), workers=4))
    return businesses, leads, client.requests, resolver.queries


def test_directories_are_never_visited(demo_run):
    businesses, _, requests, _ = demo_run
    assert any("yelp.com" in business.website for business in businesses)  # one is listed...
    assert any(business.website == "movedfencing.test" for business in businesses)  # ...one redirects to Facebook
    for url in requests:
        host = host_of(url)
        assert classify_host(host).kind != "directory", url
        assert not any(name in host for name in ("google", "yelp", "facebook", "bbb", "angi", "yellowpages"))


def test_only_their_own_websites_are_read(demo_run):
    businesses, _, requests, _ = demo_run
    theirs = set()
    for business in businesses:
        address = normalize_website(business.website)
        if address:
            theirs.add(registrable_domain(host_of(address)))
    assert {registrable_domain(host_of(url)) for url in requests} <= theirs


def test_robots_txt_comes_first_and_only_a_few_pages_are_read(demo_run):
    _, _, requests, _ = demo_run
    seen_robots = set()
    pages = defaultdict(list)
    for url in requests:
        parts = urlsplit(url)
        origin = "%s://%s" % (parts.scheme, parts.netloc)
        if parts.path == "/robots.txt":
            seen_robots.add(origin)
            continue
        assert origin in seen_robots, "%s was read before its robots.txt" % url
        pages[origin].append(url)
    for origin, urls in pages.items():
        assert len(urls) <= 3, "only the homepage, contact and about pages: %s" % urls
        assert len(urls) == len(set(urls)), "a page was read twice: %s" % urls


def test_dns_lookups_are_only_public_email_records(demo_run):
    _, _, _, queries = demo_run
    assert queries
    assert {rdtype for _, rdtype in queries} <= {"MX", "TXT"}
