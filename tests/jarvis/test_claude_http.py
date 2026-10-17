"""ClaudeBrain through the real anthropic SDK over HTTP, against a stand-in API.

The stand-in validates what the SDK actually puts on the wire, so this catches
request-shape mistakes and history-replay problems that fakes cannot.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import anthropic
import pytest

from riya.ai.tool_service import ToolService
from riya.jarvis.agent import Agent
from riya.jarvis.brain import ClaudeBrain
from riya.tools.api import ToolAPI
from riya.tools.builtin.helpers import make_tool, props, s
from riya.tools.registry import ToolRegistry
from riya.tools.safety import SafetyPolicy


def message(content, stop="end_turn"):
    return {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
        "content": content, "stop_reason": stop, "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 5},
    }


class Api(BaseHTTPRequestHandler):
    requests: list = []
    replies: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Api.requests.append({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})
        reply = Api.replies.pop(0)
        status, payload = reply if isinstance(reply, tuple) else (200, reply)
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def api(monkeypatch):
    server = HTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Api.requests, Api.replies = [], []
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")

    yield Api, f"http://127.0.0.1:{server.server_port}"

    server.shutdown()


def service(seen):
    registry = ToolRegistry()
    registry.register(make_tool(
        "home.turn_on", "Turn something on.",
        lambda target: seen.append(target) or {"state": "on"},
        props(["target"], target=s("device")), risk="safe",
    ))

    return ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy()))


def brain_for(url, **kwargs):
    client = anthropic.Anthropic(api_key="test-key", base_url=url, max_retries=0)

    return ClaudeBrain(client=client, **kwargs)


def test_tool_loop_round_trips_thinking_and_tool_blocks(api):
    server, url = api
    server.replies = [
        message([
            {"type": "thinking", "thinking": "", "signature": "SIG123"},
            {"type": "text", "text": "Turning it on."},
            {"type": "tool_use", "id": "toolu_1", "name": "home__turn_on", "input": {"target": "lamp"}},
        ], "tool_use"),
        message([{"type": "text", "text": "The lamp is on."}]),
    ]
    seen = []
    result = Agent(brain_for(url), service(seen)).run("lamp on please")

    assert result.answer == "The lamp is on." and seen == ["lamp"]

    first, second = server.requests

    # Request shape on the wire.
    assert first["path"].startswith("/v1/messages")
    assert first["headers"]["x-api-key"] == "test-key"
    assert first["body"]["model"] == "claude-opus-5-5"
    assert first["body"]["tools"][0]["name"] == "home__turn_on"
    assert first["body"]["tools"][0]["input_schema"]["required"] == ["target"]
    assert first["body"]["cache_control"] == {"type": "ephemeral"}
    assert first["body"]["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in first["headers"]["anthropic-beta"]
    assert "RIYA" in first["body"]["system"]

    # History replay: assistant turn comes back with its thinking block intact,
    # followed by the tool_result in a single user message.
    history = second["body"]["messages"]

    assert [m["role"] for m in history] == ["user", "assistant", "user"]

    blocks = history[1]["content"]

    assert blocks[0]["type"] == "thinking" and blocks[0]["signature"] == "SIG123"
    assert blocks[2] == {"type": "tool_use", "id": "toolu_1", "name": "home__turn_on", "input": {"target": "lamp"}}
    assert history[2]["content"][0]["type"] == "tool_result"
    assert history[2]["content"][0]["tool_use_id"] == "toolu_1"
    assert '"state": "on"' in history[2]["content"][0]["content"]


def test_screenshot_results_go_out_as_image_blocks(api):
    server, url = api
    server.replies = [
        message([{"type": "tool_use", "id": "toolu_1", "name": "screen__capture", "input": {}}], "tool_use"),
        message([{"type": "text", "text": "I see a terminal."}]),
    ]
    registry = ToolRegistry()
    registry.register(make_tool("screen.capture", "Look.", lambda: {"width": 4, "_image": "iVBORw0KGgo="}, risk="safe"))
    tools = ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy()))

    result = Agent(brain_for(url, fallbacks=False), tools).run("what's on screen?")

    assert result.answer == "I see a terminal."

    content = server.requests[1]["body"]["messages"][2]["content"][0]["content"]

    assert content[1]["type"] == "image" and content[1]["source"]["media_type"] == "image/png"


def test_rejected_fallbacks_parameter_degrades_and_still_answers(api):
    server, url = api
    server.replies = [
        (400, {"type": "error", "error": {"type": "invalid_request_error", "message": "fallbacks not supported"}}),
        message([{"type": "text", "text": "Still here."}]),
    ]
    result = Agent(brain_for(url), service([])).run("hello")

    assert result.answer == "Still here."
    assert "fallbacks" in server.requests[0]["body"] and "fallbacks" not in server.requests[1]["body"]


def test_refusal_stop_reason_is_surfaced(api):
    server, url = api
    server.replies = [message([], "refusal")]
    agent = Agent(brain_for(url, fallbacks=False), service([]))
    result = agent.run("something blocked")

    assert result.stopped == "refused" and agent.messages == []


def test_api_outage_is_reported_not_raised(api):
    server, url = api
    server.replies = [(500, {"type": "error", "error": {"type": "api_error", "message": "boom"}})]
    result = Agent(brain_for(url, fallbacks=False), service([])).run("hello")

    assert result.stopped == "error" and "couldn't reach my brain" in result.answer
