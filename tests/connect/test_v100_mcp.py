import json
import sys
from pathlib import Path

import pytest

from riya.connect.manager import ConnectionManager, mcp_tool, split_command
from riya.connect.mcp import HttpTransport, McpClient, McpError, StdioTransport, parse_sse, result_text
from riya.connect.store import ConnectionStore

SERVER = str(Path(__file__).resolve().parent.parent / "fixtures" / "mcp_server.py")


@pytest.fixture
def client():
    mcp = McpClient(StdioTransport([sys.executable, SERVER]), timeout=20)
    mcp.initialize()

    yield mcp

    mcp.close()


def test_stdio_initialize_lists_and_calls_tools(client):
    assert client.server_info["name"] == "riya-test-server"
    assert {t["name"] for t in client.list_tools()} == {"echo", "add", "getenv", "boom"}
    assert result_text(client.call_tool("echo", {"text": "hello"})) == "hello"
    assert result_text(client.call_tool("add", {"a": 2, "b": 3})) == "5"


def test_tool_error_is_raised(client):
    with pytest.raises(McpError, match="it broke"):
        result_text(client.call_tool("boom"))


def test_json_rpc_error_is_raised(client):
    with pytest.raises(McpError, match="unknown tool"):
        client.call_tool("nope")


def test_missing_server_command_is_a_clear_error():
    mcp = McpClient(StdioTransport(["definitely-not-a-real-binary-riya"]))

    with pytest.raises(McpError, match="Could not start"):
        mcp.initialize()


def test_mcp_tools_become_riya_tools_with_risk_from_read_only_hint(client):
    tools = {t.name: t for t in (mcp_tool("demo", client, spec) for spec in client.list_tools())}

    assert set(tools) == {"mcp.demo.echo", "mcp.demo.add", "mcp.demo.getenv", "mcp.demo.boom"}
    assert tools["mcp.demo.echo"].metadata.risk == "safe"
    assert tools["mcp.demo.add"].metadata.risk == "dangerous"
    assert tools["mcp.demo.add"].execute(a=4, b=5) == "9"


def test_manager_loads_saved_stdio_server_and_tests_it(tmp_path):
    store = ConnectionStore(tmp_path / "c.json")
    store.add("demo", "mcp", {"command": [sys.executable, SERVER], "env": {}})
    manager = ConnectionManager(store)

    try:
        names = {t.name for t in manager.tools()}
        ok, message = manager.test("demo")
    finally:
        manager.close()

    assert "mcp.demo.echo" in names
    assert ok and "4 tool(s)" in message


def test_manager_skips_a_broken_connection_instead_of_failing(tmp_path):
    store = ConnectionStore(tmp_path / "c.json")
    store.add("bad", "mcp", {"command": ["definitely-not-a-real-binary-riya"], "env": {}})
    manager = ConnectionManager(store)

    assert manager.tools() == []
    assert "bad" in manager.errors


def test_manager_test_unknown_name(tmp_path):
    ok, message = ConnectionManager(ConnectionStore(tmp_path / "c.json")).test("ghost")

    assert not ok and "ghost" in message


def test_split_command_handles_quotes():
    assert split_command('npx -y "my server"') == ["npx", "-y", "my server"]


# -- streamable HTTP ---------------------------------------------------


class FakeResponse:
    def __init__(self, payload=None, text=None, kind="application/json", status=200, headers=None):
        self._payload = payload
        self.text = text if text is not None else json.dumps(payload)
        self.status_code = status
        self.headers = {"Content-Type": kind, **(headers or {})}

    def json(self):
        return json.loads(self.text)


class FakeHttp:
    def __init__(self):
        self.calls = []

    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append((url, json, dict(headers)))
        method = json.get("method")

        if method == "initialize":
            return FakeResponse(
                {"jsonrpc": "2.0", "id": json["id"], "result": {"serverInfo": {"name": "http-srv"}}},
                headers={"Mcp-Session-Id": "abc"},
            )

        if method == "tools/list":
            body = {"jsonrpc": "2.0", "id": json["id"], "result": {"tools": [{"name": "ping", "inputSchema": {}}]}}

            return FakeResponse(text="event: message\ndata: " + __import__("json").dumps(body) + "\n\n", kind="text/event-stream")

        if "id" not in json:
            return FakeResponse({}, status=202)

        return FakeResponse({"jsonrpc": "2.0", "id": json["id"], "result": {"content": [{"type": "text", "text": "pong"}]}})

    def delete(self, *a, **k):
        pass


def test_streamable_http_json_and_sse_and_session_header():
    http = FakeHttp()
    client = McpClient(HttpTransport("http://x/mcp", {"Authorization": "Bearer t"}, session=http))

    client.initialize()

    assert client.server_info["name"] == "http-srv"
    assert [t["name"] for t in client.list_tools()] == ["ping"]
    assert result_text(client.call_tool("ping")) == "pong"
    assert http.calls[1][2]["Mcp-Session-Id"] == "abc"
    assert http.calls[0][2]["Authorization"] == "Bearer t"
    assert "text/event-stream" in http.calls[0][2]["Accept"]


def test_http_error_status_raises():
    class Bad(FakeHttp):
        def post(self, *a, **k):
            return FakeResponse(text="nope", status=500)

    with pytest.raises(McpError, match="500"):
        McpClient(HttpTransport("http://x", session=Bad())).initialize()


def test_parse_sse_multiple_events():
    text = 'data: {"a": 1}\n\nevent: x\ndata: {"b": 2}\n\n'

    assert list(parse_sse(text)) == [{"a": 1}, {"b": 2}]


def test_tools_left_out_of_a_connection_are_not_offered(tmp_path):
    from riya.connect.manager import ConnectionManager
    from riya.connect.store import ConnectionStore

    store = ConnectionStore(path=tmp_path / "connections.json")
    store.add("far", "mcp", {"command": ["x"]})
    assert store.skip_tools("far", ["ask_other_ai"]) == ["ask_other_ai"]

    class Client:
        def list_tools(self):
            return [{"name": "read_things", "description": "", "inputSchema": {}}, {"name": "ask_other_ai", "description": "", "inputSchema": {}}]

    manager = ConnectionManager(store)
    manager._mcp_client = lambda name, entry: Client()
    names = [t.name for t in manager.tools_for("far", store.get("far"))]

    assert names == ["mcp.far.read_things"]
    assert store.skip_tools("far", ["ask_other_ai"], skip=False) == []
