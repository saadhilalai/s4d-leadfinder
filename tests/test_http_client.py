"""The real urllib client, tested against a tiny web server on this computer."""

import gzip
import http.server
import threading

import pytest

from leadfinder.http_client import UrllibHttpClient

UA = "S4D-LeadFinder/1.0 (test)"


class Handler(http.server.BaseHTTPRequestHandler):
    seen_user_agents = []

    def log_message(self, *args):  # keep test output quiet
        pass

    def do_GET(self):
        Handler.seen_user_agents.append(self.headers.get("User-Agent"))
        if self.path == "/":
            self._send(200, b"<html><body>Home</body></html>")
        elif self.path == "/moved":
            self.send_response(301)
            self.send_header("Location", "/")
            self.end_headers()
        elif self.path == "/gzip":
            body = gzip.compress(b"<html><body>Squeezed</body></html>")
            self._send(200, body, extra={"Content-Encoding": "gzip"})
        elif self.path == "/big":
            self._send(200, b"x" * 5000)
        else:
            self._send(404, b"<h1>Not found</h1>")

    def _send(self, status, body, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture(scope="module")
def server():
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    yield "http://127.0.0.1:%d" % httpd.server_address[1]
    httpd.shutdown()
    httpd.server_close()


def test_sends_our_user_agent_and_reads_the_page(server):
    Handler.seen_user_agents.clear()
    response = UrllibHttpClient(UA, timeout=5).get(server + "/")
    assert response.status == 200
    assert b"Home" in response.body
    assert response.content_type == "text/html"
    assert response.charset == "utf-8"
    assert Handler.seen_user_agents == [UA]


def test_redirects_are_handed_back_not_followed(server):
    response = UrllibHttpClient(UA, timeout=5).get(server + "/moved")
    assert response.status == 301
    assert response.header("Location") == "/"


def test_errors_come_back_as_status_codes(server):
    assert UrllibHttpClient(UA, timeout=5).get(server + "/nothing").status == 404


def test_gzip_is_unpacked(server):
    response = UrllibHttpClient(UA, timeout=5).get(server + "/gzip")
    assert b"Squeezed" in response.body


def test_big_pages_are_cut_off(server):
    response = UrllibHttpClient(UA, timeout=5, max_bytes=1000).get(server + "/big")
    assert len(response.body) == 1000


def test_refused_connection_is_explained(server):
    # Bind and close a socket to find a port nobody is listening on.
    import socket

    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    response = UrllibHttpClient(UA, timeout=5).get("http://127.0.0.1:%d/" % port)
    assert response.status == 0
    assert response.error_kind == "refused"
    assert "refused" in response.error
