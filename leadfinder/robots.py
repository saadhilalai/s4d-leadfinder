"""Reading robots.txt, following RFC 9309.

robots.txt is how a website owner tells automated visitors which pages
they may read. The tool reads it before any page on a site and obeys the
rules written for its own name ("S4D-LeadFinder") or, when there are
none, the rules for every robot ("*").

Python's built-in robots.txt reader is not used because it applies the
first matching rule instead of the most specific one, and it does not
understand "*" and "$" in paths.
"""

from __future__ import annotations

import functools
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple
from urllib.parse import quote


@dataclass
class RobotsRules:
    """The rules that apply to this tool on one site."""

    rules: List[Tuple[bool, str]] = field(default_factory=list)  # (allowed, path pattern)
    crawl_delay: Optional[float] = None  # seconds asked for between requests
    disallow_all: bool = False
    reason: str = ""  # why everything is off limits, when it is

    def allows(self, path: str) -> bool:
        """May the page at this path (including any ?query) be read?"""
        if self.disallow_all:
            return False
        if path == "/robots.txt":
            return True
        path = _normalize(path or "/")
        best_length = -1
        best_allowed = True
        for allowed, pattern in self.rules:
            if not pattern:  # "Disallow:" with nothing after it blocks nothing
                continue
            if _compile(_normalize(pattern)).match(path):
                # The most specific (longest) rule wins; on a tie, Allow wins.
                if len(pattern) > best_length or (len(pattern) == best_length and allowed):
                    best_length, best_allowed = len(pattern), allowed
        return best_allowed


@dataclass
class _Group:
    agents: List[str] = field(default_factory=list)
    rules: List[Tuple[bool, str]] = field(default_factory=list)
    crawl_delay: Optional[float] = None


def product_token(user_agent: str) -> str:
    """The robot's name: "S4D-LeadFinder/1.0 (...)" -> "S4D-LeadFinder"."""
    match = re.match(r"\s*([A-Za-z0-9_-]+)", user_agent)
    return match.group(1) if match else user_agent.strip()


def _agent_token(value: str) -> str:
    value = value.strip().lower()
    if value.startswith("*"):
        return "*"
    match = re.match(r"[a-z0-9_-]+", value)
    return match.group(0) if match else ""


def _normalize(path: str) -> str:
    """Percent-encode non-ASCII characters and upper-case %xx escapes."""
    path = quote(path, safe="/?:@&=+$,;%*!'()~-._#[]")
    return re.sub(r"%[0-9a-fA-F]{2}", lambda match: match.group(0).upper(), path)


@functools.lru_cache(maxsize=2048)
def _compile(pattern: str):
    anchored = pattern.endswith("$")
    body = pattern[:-1] if anchored else pattern
    regex = ".*".join(re.escape(part) for part in body.split("*"))
    return re.compile(regex + (r"\Z" if anchored else ""))


def parse_robots(text: str, robot_name: str) -> RobotsRules:
    """Pick out the rules for robot_name from a robots.txt file."""
    token = robot_name.lower()
    groups: List[_Group] = []
    current: Optional[_Group] = None
    reading_agents = False

    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower().replace(" ", "-")
        value = value.strip()
        if key in ("user-agent", "useragent"):
            if current is None or not reading_agents:
                current = _Group()
                groups.append(current)
            current.agents.append(_agent_token(value))
            reading_agents = True
        elif key in ("allow", "disallow"):
            reading_agents = False
            if current is not None:
                current.rules.append((key == "allow", value))
        elif key == "crawl-delay":
            reading_agents = False
            if current is not None:
                try:
                    delay = float(value)
                except ValueError:
                    continue
                if delay >= 0:
                    current.crawl_delay = delay
        # Other lines (Sitemap, Host...) don't concern us.

    matching = [group for group in groups if token in group.agents]
    if not matching:
        matching = [group for group in groups if "*" in group.agents]
    rules = [rule for group in matching for rule in group.rules]
    delays = [group.crawl_delay for group in matching if group.crawl_delay is not None]
    return RobotsRules(rules=rules, crawl_delay=max(delays) if delays else None)
