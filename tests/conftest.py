"""Shared test setup.

Every test runs with the network switched off: any attempt to open a
real connection or look up a real host name fails loudly. The tests use
saved DNS answers and saved web pages (tests/fixtures) instead.
"""

from pathlib import Path
import socket

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


class NetworkBlocked(RuntimeError):
    pass


def _blocked(*args, **kwargs):
    raise NetworkBlocked("Tests must not use the real network (use tests/fixtures).")


@pytest.fixture(autouse=True)
def no_real_network(monkeypatch):
    monkeypatch.setattr(socket.socket, "connect", _blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)
    monkeypatch.setattr(socket, "getaddrinfo", _blocked)
    yield


@pytest.fixture
def fixtures_dir():
    return FIXTURES


@pytest.fixture
def dns():
    """Saved fake DNS answers (tests/fixtures/dns/*.json)."""
    from leadfinder.fixtures import FixtureResolver

    return FixtureResolver.from_dir(FIXTURES / "dns")
