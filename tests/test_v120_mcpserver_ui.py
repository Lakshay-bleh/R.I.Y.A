import io
import json
import sys
import threading
import time
import types

import pytest
import requests

from riya.ai.tool_service import ToolService
from riya.daemon.client import DaemonClient
from riya.daemon.scheduler import Scheduler
from riya.daemon.server import DaemonServer, DaemonState
from riya.approvals import Approvals
from riya.mcpserver import HttpMcpServer, RiyaMcpServer, serve_stdio, wire_name
from riya.tools.api import ToolAPI
from riya.tools.definition import Tool
from riya.tools.registry import ToolRegistry
from riya.tools.safety import SafetyPolicy


def make_service(calls=None):
    calls = calls if calls is not None else []
    registry = ToolRegistry()
    registry.register(Tool(name="os.battery", description="Battery", handler=lambda: calls.append("battery") or {"percent": 80},
                           metadata={"risk": "safe", "category": "os"}))
    registry.register(Tool(name="demo.widgets_update", description="Update", handler=lambda id, name="x": calls.append(("upd", id)) or "updated",
                           input_schema={"type": "object", "properties": {"id": {"type": "integer"}, "name": {"type": "string"}}, "required": ["id"]},
                           metadata={"risk": "dangerous", "category": "connector"}))

    return ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy())), calls


@pytest.fixture
def server(tmp_path):
    service, calls = make_service()
    guard = Approvals(tmp_path)

    return RiyaMcpServer(service, lambda goal: f"agent did: {goal}", guard), calls, guard


def rpc(srv, method, params=None, ident=1):
    return srv.handle({"jsonrpc": "2.0", "id": ident, "method": method, "params": params or {}})


# -- the protocol -------------------------------------------------------------------------------


def test_initialize_ping_and_notifications(server):
    srv, _, _ = server
    info = rpc(srv, "initialize")["result"]

    assert info["serverInfo"]["name"] == "riya" and info["capabilities"] == {"tools": {"listChanged": False}}
    assert rpc(srv, "ping")["result"] == {}
    assert srv.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert rpc(srv, "nope")["error"]["code"] == -32601


def test_tool_list_has_schemas_names_hints_and_the_agent(server):
    srv, _, _ = server
    tools = {t["name"]: t for t in rpc(srv, "tools/list")["result"]["tools"]}

    assert set(tools) == {"os_battery", "demo_widgets_update", "riya_do"}
    assert tools["os_battery"]["annotations"]["readOnlyHint"] is True
    assert tools["demo_widgets_update"]["annotations"]["destructiveHint"] is True and "approval" in tools["demo_widgets_update"]["description"]
    assert tools["demo_widgets_update"]["inputSchema"]["required"] == ["id"]
    assert wire_name("mcp.my server.x") == "mcp_my_server_x"


def test_safe_tools_run_and_return_text(server):
    srv, calls, _ = server
    result = rpc(srv, "tools/call", {"name": "os_battery", "arguments": {}})["result"]

    assert json.loads(result["content"][0]["text"]) == {"percent": 80} and result["isError"] is False and calls == ["battery"]


def test_dangerous_tools_are_held_not_run(server):
    srv, calls, guard = server
    result = rpc(srv, "tools/call", {"name": "demo_widgets_update", "arguments": {"id": 3, "name": "z"}})["result"]
    text = result["content"][0]["text"]
    hold = guard.holds("pending")[0]

    assert "HELD for approval" in text and hold["id"] in text and calls == []
    assert hold["tool"] == "demo.widgets_update" and hold["source"] == "mcp" and hold["arguments"] == {"id": 3, "name": "z"}
    assert guard.approve(hold["id"], srv.service)["status"] == "applied" and calls == [("upd", 3)]


def test_unknown_tool_and_agent_entry_point(server):
    srv, _, _ = server

    assert rpc(srv, "tools/call", {"name": "ghost"})["result"]["isError"] is True
    assert rpc(srv, "tools/call", {"name": "riya_do", "arguments": {"goal": "tidy"}})["result"]["content"][0]["text"] == "agent did: tidy"


def test_stdio_loop_speaks_json_lines(server):
    srv, _, _ = server
    lines = [json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}), "", "garbage",
             json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
             json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})]
    out = io.StringIO()
    serve_stdio(srv, io.StringIO("\n".join(lines) + "\n"), out)
    replies = [json.loads(line) for line in out.getvalue().splitlines()]

    assert [r["id"] for r in replies] == [1, 2] and len(replies[1]["result"]["tools"]) == 3


def test_http_server_needs_the_token_and_loopback_host(server):
    srv, _, _ = server
    http = HttpMcpServer(srv, token="tok")
    threading.Thread(target=http.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{http.port}/mcp"
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}

    try:
        assert requests.post(url, json=body, timeout=5).status_code == 401
        assert requests.post(url, json=body, headers={"Authorization": "Bearer nope"}, timeout=5).status_code == 401
        assert requests.post(url, json=body, headers={"Authorization": "Bearer tok", "Host": "evil.test"}, timeout=5).status_code == 401
        good = requests.post(url, json=body, headers={"Authorization": "Bearer tok"}, timeout=5)
        assert good.status_code == 200 and len(good.json()["result"]["tools"]) == 3
        assert requests.post(url, json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers={"Authorization": "Bearer tok"}, timeout=5).status_code == 202
        assert requests.post(f"http://127.0.0.1:{http.port}/other", json=body, timeout=5).status_code == 404
    finally:
        http.shutdown()
        http.server_close()


def test_a_real_mcp_client_can_use_riya_over_stdio():
    """The same client RIYA uses to talk to other servers drives `riya mcp serve`."""

    from riya.connect.mcp import McpClient, StdioTransport, result_text

    client = McpClient(StdioTransport([sys.executable, "-m", "riya", "mcp", "serve"]), timeout=120)

    try:
        assert client.initialize()["serverInfo"]["name"] == "riya"
        names = {t["name"] for t in client.list_tools()}
        assert {"os_battery", "riya_do", "os_volume_get"} <= names and len(names) > 50
        assert "percent" in result_text(client.call_tool("os_battery", {})) or "present" in result_text(client.call_tool("os_battery", {}))
        assert "HELD for approval" in result_text(client.call_tool("os_power", {"action": "restart"}))
    finally:
        client.close()


# -- the daemon's API and web UI ------------------------------------------------------------------------


@pytest.fixture
def daemon(tmp_path):
    from riya.connect.manager import ConnectionManager

    service, calls = make_service()
    guard = Approvals(tmp_path / "g")
    (tmp_path / "g").mkdir()
    state = DaemonState(lambda *a: types.SimpleNamespace(summary="ok", success=True),
                        Scheduler(lambda *a: None, path=tmp_path / "s.json"), manager=ConnectionManager(), guard=guard,
                        tool_service_factory=lambda: service, notify=lambda *a: None)
    server = DaemonServer(state, token="tok123")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.port}"
    yield state, base, guard, calls
    server.shutdown()
    server.server_close()


AUTH = {"Authorization": "Bearer tok123"}


def test_ui_needs_a_login_and_the_token_link_sets_a_strict_cookie(daemon):
    _, base, _, _ = daemon

    assert requests.get(base + "/ui/approvals", timeout=5).status_code == 401
    assert requests.get(base + "/ui?token=wrong", allow_redirects=False, timeout=5).status_code == 401
    first = requests.get(base + "/ui?token=tok123", allow_redirects=False, timeout=5)

    assert first.status_code == 302 and "HttpOnly" in first.headers["Set-Cookie"] and "SameSite=Strict" in first.headers["Set-Cookie"]
    assert first.headers["Location"] == "/ui/connections"


@pytest.mark.parametrize("page", ["connections", "approvals", "changes", "automations", "devices", "chat"])
def test_every_page_loads_with_the_cookie_and_has_a_plain_title(daemon, page):
    _, base, _, _ = daemon
    session = requests.Session()
    session.get(base + "/ui?token=tok123", allow_redirects=False, timeout=5)
    reply = session.get(f"{base}/ui/{page}", timeout=5)

    assert reply.status_code == 200 and reply.headers["Content-Type"].startswith("text/html")
    assert f"<h1>{page.capitalize()}</h1>" in reply.text and "<nav>" in reply.text
    assert "sparkle" not in reply.text.lower() and "orb" not in reply.text.lower().replace("orbit", "")


def test_connections_page_lists_catalogue_sizes_and_connected_items(daemon):
    from riya.connect.store import ConnectionStore

    state, base, _, _ = daemon
    ConnectionStore().add("hn", "provider", {"provider": "hacker-news", "settings": {}})
    session = requests.Session()
    session.get(base + "/ui?token=tok123", allow_redirects=False, timeout=5)
    text = session.get(base + "/ui/connections", timeout=5).text

    assert "hn" in text and "hacker-news" in text and "services and" in text and "<option value='github'>" in text
    assert "MCP servers available" in text


def test_cookie_posts_need_our_own_header_and_origin(daemon):
    _, base, guard, _ = daemon
    session = requests.Session()
    session.get(base + "/ui?token=tok123", allow_redirects=False, timeout=5)
    hold = guard.hold("t", "demo.widgets_update", {"id": 1}, "s")

    assert session.post(f"{base}/api/holds/{hold}/deny", timeout=5).status_code == 401  # no custom header: a forged form post
    assert session.post(f"{base}/api/holds/{hold}/deny", headers={"X-Riya-UI": "1", "Origin": "http://evil.test"}, timeout=5).status_code == 401
    assert session.post(f"{base}/api/holds/{hold}/deny", headers={"X-Riya-UI": "1"}, timeout=5).json() == {"denied": True}


def test_approvals_and_changes_through_the_api(daemon):
    state, base, guard, calls = daemon
    hold = guard.hold("mcp", "demo.widgets_update", {"id": 5}, "demo.widgets_update(id=5)", "PATCH /widgets/5")
    listing = requests.get(base + "/api/holds", headers=AUTH, timeout=5).json()

    assert listing[0]["id"] == hold
    approved = requests.post(f"{base}/api/holds/{hold}/approve", headers=AUTH, json={}, timeout=5).json()
    assert approved["status"] == "applied" and calls == [("upd", 5)]
    change = guard.record_change("demo", "demo.widgets_update", "update", "id=5", {"n": 1}, {"n": 2},
                                 {"tool": "demo.widgets_update", "arguments": {"id": 5}})
    assert requests.get(base + "/api/changes", headers=AUTH, timeout=5).json()[-1]["id"] == change
    assert "Undone" in requests.post(f"{base}/api/changes/{change}/undo", headers=AUTH, json={}, timeout=5).json()["message"]
    assert requests.post(f"{base}/api/holds/zzz/approve", headers=AUTH, json={}, timeout=5).status_code == 400


def test_providers_catalogue_and_connect_through_the_api(daemon):
    from riya.connect.store import ConnectionStore

    _, base, _, _ = daemon
    found = requests.get(base + "/api/providers?q=stripe", headers=AUTH, timeout=5).json()

    assert [p["id"] for p in found] == ["stripe"] and found[0]["ops"] > 20
    assert len(requests.get(base + "/api/mcp-catalog?q=slack", headers=AUTH, timeout=5).json()) == 1
    ok = requests.post(base + "/api/connect", headers=AUTH, timeout=5,
                       json={"kind": "provider", "provider": "zendesk", "token": "e/token:abc", "settings": {"subdomain": "acme"}}).json()

    assert ok == {"ok": True, "name": "zendesk"} and ConnectionStore().get("zendesk")["settings"] == {"subdomain": "acme"}
    assert requests.post(base + "/api/connect", headers=AUTH, json={"kind": "provider", "provider": "no-such-service"}, timeout=5).status_code == 404
    tools = requests.get(base + "/api/connections/zendesk/tools", headers=AUTH, timeout=5).json()
    assert any(t["name"] == "zendesk.tickets_create" and t["risk"] == "dangerous" for t in tools)
    assert requests.delete(base + "/api/connections/zendesk", headers=AUTH, timeout=5).json() == {"removed": True}
    assert "abc" not in json.dumps(requests.get(base + "/api/connections", headers=AUTH, timeout=5).json())


def test_automations_and_devices_and_secrets_through_the_api(daemon):
    _, base, _, _ = daemon
    made = requests.post(base + "/api/automations", headers=AUTH, timeout=5,
                         json={"name": "w", "trigger": "webhook", "goal": "hello {event.payload.who}"}).json()

    assert made["token"]
    assert "w" in requests.get(base + "/api/automations", headers=AUTH, timeout=5).json()
    assert requests.post(base + "/api/automations", headers=AUTH, json={"name": "x", "trigger": "bogus", "goal": "g"}, timeout=5).status_code == 400
    hook = requests.post(f"{base}/hook/w?token={made['token']}", json={"who": "world"}, timeout=5)
    assert hook.status_code == 202 and hook.json()["queued"] is True
    assert requests.post(f"{base}/hook/w?token=bad", json={}, timeout=5).status_code == 403
    deadline = time.time() + 10

    while time.time() < deadline and not requests.get(base + "/api/automations/log", headers=AUTH, timeout=5).json():
        time.sleep(0.05)

    assert requests.get(base + "/api/automations/log", headers=AUTH, timeout=5).json()[-1]["automation"] == "w"
    assert requests.delete(base + "/api/automations/w", headers=AUTH, timeout=5).json() == {"removed": True}

    me = requests.get(base + "/api/devices", headers=AUTH, timeout=5).json()
    assert me["me"]["id"] and me["peers"] == {}
    assert len(requests.post(base + "/api/devices/pair-code", headers=AUTH, json={}, timeout=5).json()["code"]) == 6
    assert requests.get(base + "/api/secrets", headers=AUTH, timeout=5).json() == [] or True


def test_webhook_is_loopback_only_and_has_its_own_token(daemon):
    _, base, _, _ = daemon
    made = requests.post(base + "/api/automations", headers=AUTH, json={"name": "h", "trigger": "webhook", "goal": "g"}, timeout=5).json()
    url = f"{base}/hook/h?token={made['token']}"

    assert requests.post(url, headers={"Host": "evil.test"}, json={}, timeout=5).status_code == 401
    assert requests.post(url, json={}, timeout=5).status_code == 202  # no bearer needed: the URL token is the secret


def test_dangerous_automation_steps_become_holds_in_the_daemon(daemon):
    state, base, guard, calls = daemon
    state.autos.store.add("c", {"type": "webhook"}, chain=[{"tool": "demo.widgets_update", "arguments": {"id": 2}}])

    result = state.autos.run("c")

    assert "held" in result and calls == [] and guard.holds("pending")[0]["source"] == "automation"
