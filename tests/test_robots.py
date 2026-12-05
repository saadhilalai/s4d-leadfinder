"""robots.txt rules (RFC 9309)."""

import pytest

from leadfinder.robots import RobotsRules, parse_robots, product_token

NAME = "S4D-LeadFinder"


def allows(text, path, name=NAME):
    return parse_robots(text, name).allows(path)


def test_product_token():
    assert product_token("S4D-LeadFinder/1.0 (+https://example.test)") == "S4D-LeadFinder"


def test_no_rules_allows_everything():
    assert allows("", "/")
    assert allows("# just a comment\n", "/contact")


def test_disallow_everything():
    text = "User-agent: *\nDisallow: /\n"
    assert not allows(text, "/")
    assert not allows(text, "/contact")


def test_empty_disallow_blocks_nothing():
    assert allows("User-agent: *\nDisallow:\n", "/contact")


def test_rules_for_our_name_replace_the_star_rules():
    text = (
        "User-agent: *\n"
        "Disallow: /\n"
        "\n"
        "User-agent: S4D-LeadFinder\n"
        "Disallow: /private/\n"
    )
    assert allows(text, "/contact")
    assert not allows(text, "/private/page")
    assert not allows(text, "/contact", name="SomeOtherBot")


def test_our_name_matches_case_insensitively_and_ignores_version():
    text = "User-agent: s4d-leadfinder/2.0\nDisallow: /contact\n"
    assert not allows(text, "/contact")
    assert allows(text, "/")


def test_longest_rule_wins():
    text = "User-agent: *\nDisallow: /\nAllow: /contact\n"
    assert allows(text, "/contact")
    assert allows(text, "/contact-us")
    assert not allows(text, "/about")

    # Python's built-in reader gets this one wrong (first match wins).
    text = "User-agent: *\nAllow: /\nDisallow: /contact\n"
    assert not allows(text, "/contact")
    assert allows(text, "/")


def test_allow_wins_a_tie():
    text = "User-agent: *\nDisallow: /page\nAllow: /page\n"
    assert allows(text, "/page")


def test_wildcards_and_end_anchor():
    text = "User-agent: *\nDisallow: /*.pdf$\nDisallow: /*?print=\n"
    assert not allows(text, "/files/brochure.pdf")
    assert allows(text, "/files/brochure.pdf?download=1")
    assert not allows(text, "/contact?print=1")
    assert allows(text, "/contact")


def test_groups_with_several_user_agents_and_merged_groups():
    text = (
        "User-agent: Googlebot\n"
        "User-agent: S4D-LeadFinder\n"
        "Disallow: /a\n"
        "\n"
        "User-agent: S4D-LeadFinder\n"
        "Disallow: /b\n"
    )
    assert not allows(text, "/a")
    assert not allows(text, "/b")
    assert allows(text, "/c")


def test_rules_before_any_user_agent_are_ignored_and_comments_stripped():
    text = "Disallow: /\nUser-agent: * # everyone\nDisallow: /private # keep out\n"
    assert allows(text, "/")
    assert not allows(text, "/private")


def test_crawl_delay():
    rules = parse_robots("User-agent: *\nCrawl-delay: 7\n", NAME)
    assert rules.crawl_delay == 7
    assert parse_robots("User-agent: *\nCrawl-delay: soon\n", NAME).crawl_delay is None


def test_robots_txt_itself_is_always_allowed():
    assert allows("User-agent: *\nDisallow: /\n", "/robots.txt")


def test_percent_encoding_is_compared_fairly():
    text = "User-agent: *\nDisallow: /caf%c3%a9\n"
    assert not allows(text, "/café")
    assert not allows(text, "/caf%C3%A9")


@pytest.mark.parametrize("path", ["/", "/contact"])
def test_disallow_all_flag(path):
    assert not RobotsRules(disallow_all=True).allows(path)
