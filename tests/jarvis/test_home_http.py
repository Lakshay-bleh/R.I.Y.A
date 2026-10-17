"""Home Assistant client over real HTTP, against a local stand-in server."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from riya.tools.builtin.home import HomeAssistant, HomeError, HomeTools
from tests.jarvis.test_home import STATES


class Handler(BaseHTTPRequestHandler):
    log = []

    def _send(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _authorized(self):
        return self.headers.get("Authorization") == "Bearer good-token"

    def do_GET(self):
        if not self._authorized():
            return self._send(401, {"message": "unauthorized"})

        if self.path == "/api/states":
            return self._send(200, STATES)

        self._send(404, {})

    def do_POST(self):
        if not self._authorized():
            return self._send(401, {})

        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Handler.log.append((self.path, body, self.headers["Content-Type"]))
        self._send(200, [])

    def log_message(self, *args):
        pass


@pytest.fixture
def server(monkeypatch):
    http = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    Handler.log = []
    # A sandbox/corporate proxy must not intercept loopback traffic.
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")

    yield f"http://127.0.0.1:{http.server_port}"

    http.shutdown()


def test_full_round_trip_over_http(server):
    home = HomeTools(HomeAssistant(server, "good-token"))
    home.turn_on("kitchen", brightness_pct=40)

    assert Handler.log == [
        ("/api/services/light/turn_on",
         {"entity_id": "light.kitchen", "brightness_pct": 40},
         "application/json"),
    ]


def test_wrong_token_is_reported_cleanly(server):
    with pytest.raises(HomeError, match="rejected the token"):
        HomeTools(HomeAssistant(server, "bad")).list()


def test_unreachable_host_is_reported_cleanly():
    with pytest.raises(HomeError, match="Could not reach"):
        HomeAssistant("http://127.0.0.1:9", "t", timeout=1).states()
