"""Shared test setup.

Every test runs with the outside network switched off: any attempt to
reach a real host fails loudly. The tests use saved DNS answers and
saved web pages (tests/fixtures) instead. Only this computer's own
loopback address (127.0.0.1) stays reachable, for the test that runs a
tiny local web server.
"""

from pathlib import Path
import socket

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
_LOOPBACK = ("127.0.0.1", "::1", "localhost")

_real_connect = socket.socket.connect
_real_connect_ex = socket.socket.connect_ex
_real_getaddrinfo = socket.getaddrinfo


class NetworkBlocked(RuntimeError):
    pass


def _host(address):
    return address[0] if isinstance(address, tuple) else None


def _guarded_connect(sock, address, *args):
    host = _host(address)
    if host is not None and host not in _LOOPBACK:
        raise NetworkBlocked("Tests must not use the real network (tried %r)." % (address,))
    return _real_connect(sock, address, *args)


def _guarded_connect_ex(sock, address, *args):
    host = _host(address)
    if host is not None and host not in _LOOPBACK:
        raise NetworkBlocked("Tests must not use the real network (tried %r)." % (address,))
    return _real_connect_ex(sock, address, *args)


def _guarded_getaddrinfo(host, *args, **kwargs):
    if host not in _LOOPBACK:
        raise NetworkBlocked("Tests must not look up real host names (tried %r)." % (host,))
    return _real_getaddrinfo(host, *args, **kwargs)


@pytest.fixture(autouse=True)
def no_real_network(monkeypatch):
    monkeypatch.setattr(socket.socket, "connect", _guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", _guarded_connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", _guarded_getaddrinfo)
    yield


@pytest.fixture
def fixtures_dir():
    return FIXTURES


@pytest.fixture
def dns():
    """Saved fake DNS answers (tests/fixtures/dns/*.json)."""
    from leadfinder.fixtures import FixtureResolver

    return FixtureResolver.from_dir(FIXTURES / "dns")


class FakeClock:
    """A clock that only moves when the code under test 'sleeps'."""

    def __init__(self):
        self.now = 1000.0
        self.sleeps = []

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(round(seconds, 3))
        self.now += seconds


@pytest.fixture
def clock():
    return FakeClock()
