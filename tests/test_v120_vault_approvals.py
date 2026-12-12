import json
import os
import types

import pytest

from riya.connect import secrets
from riya.connect.secrets import ScopedVault, delete_secret, get_secret, list_secrets, rotate_secret, scrub, set_secret
from riya.approvals import Approvals
from riya.paths import riya_home

SECRET = "sk-live-ABCDEFGH12345678"


@pytest.fixture(autouse=True)
def no_keyring(monkeypatch):
    monkeypatch.setattr(secrets, "_keyring", lambda: None)
    secrets._known.clear()


# -- vault ---------------------------------------------------------------------------


def test_secret_round_trip_and_encrypted_at_rest():
    assert set_secret("stripe/token", SECRET) == "file"
    assert get_secret("stripe/token") == SECRET

    blob = (riya_home() / "vault.enc").read_bytes()
    assert SECRET.encode() not in blob and not (riya_home() / "secrets.json").exists()
    for path in riya_home().iterdir():
        assert SECRET.encode() not in path.read_bytes(), path.name


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_vault_files_are_owner_only():
    set_secret("a", "valuevalue")

    for name in ("vault.enc", "vault.key"):
        assert ((riya_home() / name).stat().st_mode & 0o777) == 0o600


def test_list_shows_names_and_metadata_never_values():
    set_secret("one", SECRET)
    set_secret("two", "another-secret")
    listing = list_secrets()

    assert [i["name"] for i in listing] == ["one", "two"] and listing[0]["length"] == len(SECRET)
    assert SECRET not in json.dumps(listing) and SECRET not in (riya_home() / "secrets-index.json").read_text()


def test_rotate_replaces_value_and_stamps_time():
    set_secret("k", "first-value-1")
    rotate_secret("k", "second-value-2")

    assert get_secret("k") == "second-value-2" and list_secrets()[0]["rotated"]
    with pytest.raises(KeyError):
        rotate_secret("missing", "x")


def test_delete_removes_value_and_index():
    set_secret("k", "some-secret-1")

    assert delete_secret("k") and get_secret("k") is None and list_secrets() == [] and not delete_secret("k")


def test_passphrase_mode_derives_the_key_and_a_wrong_passphrase_cannot_read(monkeypatch):
    monkeypatch.setenv("RIYA_VAULT_PASSPHRASE", "correct horse")
    set_secret("k", "pass-protected-1")

    assert not (riya_home() / "vault.key").exists() and get_secret("k") == "pass-protected-1"
    monkeypatch.setenv("RIYA_VAULT_PASSPHRASE", "wrong horse")
    assert get_secret("k") is None


def test_keyring_is_used_when_available(monkeypatch):
    store = {}
    ring = types.SimpleNamespace(
        get_keyring=lambda: types.SimpleNamespace(), set_password=lambda s, n, v: store.__setitem__((s, n), v),
        get_password=lambda s, n: store.get((s, n)), delete_password=lambda s, n: store.pop((s, n)))
    monkeypatch.setattr(secrets, "_keyring", lambda: ring)

    assert set_secret("k", "in-the-keyring-1") == "keyring" and get_secret("k") == "in-the-keyring-1"
    assert not (riya_home() / "vault.enc").exists()
    assert delete_secret("k") and ("riya", "k") not in store


def test_a_legacy_plain_file_is_upgraded_to_the_encrypted_vault():
    (riya_home() / "secrets.json").write_text(json.dumps({"old": "legacy-secret-1"}))

    assert get_secret("old") == "legacy-secret-1"
    assert (riya_home() / "vault.enc").exists() and not (riya_home() / "secrets.json").exists()


def test_scoped_vault_only_reaches_its_own_entries():
    set_secret("github/token", "gh-secret-token-1")
    vault = ScopedVault("stripe")
    vault.set("token", "stripe-secret-1")

    assert vault.get("token") == "stripe-secret-1" and vault.get("other") is None
    assert get_secret("github/token") == "gh-secret-token-1" and ScopedVault("stripe").get("github/token") is None
    assert vault.delete("token") and vault.get("token") is None


def test_scrub_blanks_known_values_and_common_key_shapes():
    set_secret("k", SECRET)
    text = f"error with {SECRET} and ghp_{'a' * 30} and AKIA{'B' * 16} and nothing else"

    assert scrub(text) == "error with *** and *** and *** and nothing else"
    assert scrub(12345) == "12345"


def test_audit_log_scrubs_values_not_just_field_names():
    from riya.agent.audit import AuditLog

    set_secret("k", SECRET)
    log = AuditLog()
    log.record("tool", output=f"server said {SECRET}", password="plain-pass-word-123")
    line = (riya_home() / "audit.jsonl").read_text()

    assert SECRET not in line and "plain-pass-word-123" not in line


def test_cli_secrets_never_prints_values(monkeypatch, capsys):
    from riya import cli_ext

    monkeypatch.setattr("sys.stdin", types.SimpleNamespace(isatty=lambda: False, readline=lambda: SECRET + "\n"))

    assert cli_ext.dispatch(["riya", "secrets", "set", "demo"]) == 0
    assert cli_ext.dispatch(["riya", "secrets", "list"]) == 0
    out = capsys.readouterr().out
    assert "demo" in out and SECRET not in out
    assert cli_ext.dispatch(["riya", "secrets", "remove", "demo"]) == 0
    assert cli_ext.dispatch(["riya", "secrets", "rotate", "nope"]) == 1
    assert cli_ext.dispatch(["riya", "secrets", "bogus"]) == 2


# -- approvals: holds -----------------------------------------------------------------------


class Service:
    """Just enough ToolService for approve()/undo()."""

    def __init__(self, success=True, value="done"):
        self.calls = []
        self.success, self.value = success, value
        approvals = types.SimpleNamespace(approve=lambda name, once=False: self.calls.append(("approve", name)),
                                          revoke=lambda name: self.calls.append(("revoke", name)))
        self.api = types.SimpleNamespace(safety=types.SimpleNamespace(approvals=approvals))

    def execute_tool(self, name, /, **args):
        self.calls.append(("run", name, args))

        return types.SimpleNamespace(success=self.success, value=self.value, error="boom")


def test_hold_lifecycle_approve_runs_once_through_the_safety_gate(tmp_path):
    guard, service = Approvals(tmp_path), Service()
    hold_id = guard.hold("mcp", "os.power", {"action": "restart"}, "os.power(restart)", "preview text")
    pending = guard.holds("pending")

    assert [h["id"] for h in pending] == [hold_id] and guard.newest_pending()["id"] == hold_id
    result = guard.approve(hold_id, service)

    assert result["status"] == "applied" and result["result"] == "done"
    assert service.calls == [("approve", "os.power"), ("run", "os.power", {"action": "restart"}), ("revoke", "os.power")]
    with pytest.raises(ValueError, match="already applied"):
        guard.approve(hold_id, service)
    with pytest.raises(KeyError):
        guard.approve("nope", service)


def test_failed_hold_is_recorded_and_deny_blocks_running(tmp_path):
    guard = Approvals(tmp_path)
    failing = guard.hold("daemon", "x.y", {}, "x")

    assert guard.approve(failing, Service(success=False))["status"] == "failed"
    denied = guard.hold("daemon", "x.y", {}, "x")
    service = Service()

    assert guard.deny(denied) and not guard.deny(denied) and not guard.deny("zzz")
    with pytest.raises(ValueError):
        guard.approve(denied, service)
    assert service.calls == []


def test_old_holds_expire(tmp_path, monkeypatch):
    guard = Approvals(tmp_path)
    hold_id = guard.hold("daemon", "x.y", {}, "x")
    import time

    real = time.time
    monkeypatch.setattr("riya.approvals.time.time", lambda: real() + 25 * 3600)

    assert guard.get_hold(hold_id)["status"] == "expired" and guard.holds("pending") == []


def test_hold_confirm_callback_parks_the_call_with_its_preview(tmp_path):
    guard = Approvals(tmp_path)
    tool = types.SimpleNamespace(name="demo.widgets_update", preview=lambda args: f"PATCH /w/{args['id']}")
    hold_id = guard.hold_confirm("automation")(tool, {"id": 4})
    hold = guard.get_hold(hold_id)

    assert hold["source"] == "automation" and hold["preview"] == "PATCH /w/4" and "demo.widgets_update(id=4)" in hold["summary"]


def test_hold_text_is_scrubbed_of_secrets(tmp_path):
    set_secret("k", SECRET)
    guard = Approvals(tmp_path)
    hold_id = guard.hold("x", "t", {"a": 1}, f"using {SECRET}", f"header {SECRET}")

    assert SECRET not in json.dumps(guard.get_hold(hold_id))


def test_agent_reports_a_hold_back_to_the_model(tmp_path):
    from riya.agent.loop import AgentLoop
    from riya.ai.tool_service import ToolService
    from riya.ai.toolturn import ToolCall, ToolTurn
    from riya.tools.api import ToolAPI
    from riya.tools.definition import Tool
    from riya.tools.registry import ToolRegistry
    from riya.tools.safety import SafetyPolicy

    guard, ran = Approvals(tmp_path), []
    registry = ToolRegistry()
    registry.register(Tool(name="t.write", description="w", handler=lambda: ran.append(1), metadata={"risk": "dangerous"}))
    service = ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy()))

    class Script:
        supports_tools = True
        turns = [ToolTurn(tool_calls=[ToolCall("1", "t.write", {})]), ToolTurn(text="It is waiting for your approval.")]
        seen = []

        def chat_with_tools(self, messages, tools, config=None):
            self.seen.append(list(messages))

            return self.turns.pop(0)

    backend = Script()
    result = AgentLoop(backend, service, confirm=guard.hold_confirm("daemon"), on_event=None).run("do it")

    assert ran == [] and len(guard.holds("pending")) == 1
    tool_msg = [m for m in backend.seen[-1] if m["role"] == "tool"][0]["content"]
    assert "HELD for approval" in tool_msg and guard.holds("pending")[0]["id"] in tool_msg
    assert "approval" in result.summary


def test_run_tool_helper_runs_safe_holds_dangerous_and_blocks_never_allowed(tmp_path):
    from riya.ai.tool_service import ToolService
    from riya.guarded import run_tool
    from riya.tools.api import ToolAPI
    from riya.tools.builtin.oscontrol import OSControlTool, create_oscontrol_tools
    from riya.tools.definition import Tool
    from riya.tools.registry import ToolRegistry
    from riya.tools.safety import SafetyPolicy

    registry = ToolRegistry()
    registry.register(Tool(name="t.read", description="r", handler=lambda: "v", metadata={"risk": "safe"}))
    registry.register(Tool(name="t.write", description="w", handler=lambda: "wrote", metadata={"risk": "dangerous"}))
    registry.register_all([t for t in create_oscontrol_tools(OSControlTool(object())) if t.name == "os.run"])
    service = ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy()))
    guard = Approvals(tmp_path)

    assert run_tool(service, guard, "t.read", {}, "x") == "v"
    held = run_tool(service, guard, "t.write", {}, "device:abc")
    assert "held" in held and guard.get_hold(held["held"])["source"] == "device:abc"
    assert run_tool(service, guard, "t.write", {}, "x", autonomous=True) == "wrote"
    with pytest.raises(PermissionError, match="never allowed"):
        run_tool(service, guard, "os.run", {"command": "rm -rf /"}, "x", autonomous=True)
    with pytest.raises(KeyError):
        run_tool(service, guard, "ghost", {}, "x")


# -- approvals: changes ------------------------------------------------------------------------


def test_changes_log_status_and_undo_runs_the_recipe(tmp_path):
    guard, service = Approvals(tmp_path), Service()
    cid = guard.record_change("demo", "demo.widgets_update", "update widgets", "id=1", {"name": "old"}, {"name": "new"},
                              {"tool": "demo.widgets_update", "arguments": {"id": 1, "name": "old"}})

    assert guard.get_change(cid)["status"] == "applied"
    assert "Undone" in guard.undo(cid, service)
    assert ("run", "demo.widgets_update", {"id": 1, "name": "old"}) in service.calls
    assert guard.get_change(cid)["status"] == "undone" and len(guard.changes()) == 1
    with pytest.raises(ValueError, match="already undone"):
        guard.undo(cid, service)


def test_undo_is_refused_when_there_is_no_way_back_or_it_fails(tmp_path):
    guard = Approvals(tmp_path)
    no_way = guard.record_change("demo", "t", "post x", "/x", None, {"a": 1}, None)

    with pytest.raises(ValueError, match="cannot be undone"):
        guard.undo(no_way, Service())
    broken = guard.record_change("demo", "t", "update", "id=1", {}, {}, {"tool": "t", "arguments": {}})
    with pytest.raises(RuntimeError, match="Undo failed"):
        guard.undo(broken, Service(success=False))
    with pytest.raises(KeyError):
        guard.undo("nope", Service())
