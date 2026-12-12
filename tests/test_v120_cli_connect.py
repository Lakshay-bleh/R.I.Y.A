import json
import sys

from riya import cli_ext
from riya.connect.store import ConnectionStore
from riya.approvals import approvals


def test_providers_listing_and_search(capsys):
    assert cli_ext.dispatch(["riya", "connect", "providers", "stripe"]) == 0
    out = capsys.readouterr().out
    assert "stripe" in out and "1 provider(s)" in out
    assert cli_ext.dispatch(["riya", "connect", "providers"]) == 0
    assert "provider(s)" in capsys.readouterr().out


def test_connect_add_provider_with_settings_and_secret_kept_out_of_the_file(capsys, tmp_path):
    assert cli_ext.dispatch(["riya", "connect", "add", "zendesk", "--token", "ZD-SECRET-TOKEN-1", "--set", "subdomain=acme", "--as", "support"]) == 0
    out = capsys.readouterr().out
    entry = ConnectionStore().get("support")

    assert "Connected Zendesk as 'support'" in out and "ZD-SECRET-TOKEN-1" not in out
    assert entry == {"kind": "provider", "provider": "zendesk", "settings": {"subdomain": "acme"}, "has_secret": True}
    assert ConnectionStore().secret("support") == "ZD-SECRET-TOKEN-1"
    for path in (ConnectionStore()._path().parent).iterdir():
        assert b"ZD-SECRET-TOKEN-1" not in path.read_bytes(), path.name


def test_connect_add_errors(capsys):
    assert cli_ext.dispatch(["riya", "connect", "add"]) == 2
    assert cli_ext.dispatch(["riya", "connect", "add", "no-such"]) == 1
    assert cli_ext.dispatch(["riya", "connect", "add", "zendesk", "--token", "x"]) == 2
    assert "--set subdomain=..." in capsys.readouterr().out


def test_connect_test_runs_a_real_style_read_through_the_engine(monkeypatch, capsys):
    from riya.connect.manager import ConnectionManager

    class Resp:
        status_code, headers, text = 200, {}, "[1,2]"

        def json(self):
            return [1, 2]

    class Http:
        def request(self, method, url, **kw):
            assert url == "https://jsonplaceholder.typicode.com/posts/1"

            return Resp()

    cli_ext.dispatch(["riya", "connect", "add", "jsonplaceholder"])
    monkeypatch.setattr("riya.cli_ext.ConnectionManager" if False else "riya.connect.manager.ConnectionManager.__init__",
                        lambda self, store=None, http_session=None: (setattr(self, "store", store or ConnectionStore()),
                                                                      setattr(self, "http_session", Http()), setattr(self, "clients", {}),
                                                                      setattr(self, "errors", {}), setattr(self, "restarts", {})) and None)

    assert cli_ext.dispatch(["riya", "connect", "test", "jsonplaceholder"]) == 0
    assert "HTTP 200" in capsys.readouterr().out


def test_approvals_cli_lists_approves_and_denies(capsys, monkeypatch):
    guard = approvals()
    ran = []
    first = guard.hold("mcp", "demo.t", {"a": 1}, "demo.t(a=1)", "preview line")
    second = guard.hold("mcp", "demo.t", {"a": 2}, "demo.t(a=2)")

    assert cli_ext.dispatch(["riya", "approvals"]) == 0
    out = capsys.readouterr().out
    assert first in out and "preview line" in out and second in out
    assert cli_ext.dispatch(["riya", "approvals", "deny", second]) == 0
    assert "denied" in capsys.readouterr().out

    class Svc:
        def __init__(self):
            approvals = type("A", (), {"approve": lambda s, n, once=False: None, "revoke": lambda s, n: None})()
            self.api = type("P", (), {"safety": type("S", (), {"approvals": approvals})()})()

        def execute_tool(self, name, /, **args):
            ran.append((name, args))

            return type("R", (), {"success": True, "value": "ok", "error": None})()

    monkeypatch.setattr("riya.cli_more._service", lambda: (Svc(), type("M", (), {"close": lambda s: None})()))
    assert cli_ext.dispatch(["riya", "approvals", "approve", first]) == 0
    assert ran == [("demo.t", {"a": 1})] and "applied" in capsys.readouterr().out
    assert cli_ext.dispatch(["riya", "approvals", "approve", first]) == 0
    assert "already applied" in capsys.readouterr().out
    assert cli_ext.dispatch(["riya", "approvals"]) == 0 and "Nothing is waiting" in capsys.readouterr().out
    assert cli_ext.dispatch(["riya", "approvals", "bogus"]) == 2


def test_changes_cli_lists_and_undoes(capsys, monkeypatch):
    guard = approvals()
    cid = guard.record_change("demo", "demo.w_update", "update w", "id=1", {"n": 1}, {"n": 2}, {"tool": "demo.w_update", "arguments": {"id": 1, "n": 1}})
    guard.record_change("demo", "demo.raw_request", "POST", "/x", None, {}, None)

    assert cli_ext.dispatch(["riya", "changes"]) == 0
    out = capsys.readouterr().out
    assert cid in out and "(undo possible)" in out

    class Svc:
        def __init__(self):
            approvals = type("A", (), {"approve": lambda s, n, once=False: None, "revoke": lambda s, n: None})()
            self.api = type("P", (), {"safety": type("S", (), {"approvals": approvals})()})()

        def execute_tool(self, name, /, **args):
            return type("R", (), {"success": True, "value": "ok", "error": None})()

    monkeypatch.setattr("riya.cli_more._service", lambda: (Svc(), type("M", (), {"close": lambda s: None})()))
    assert cli_ext.dispatch(["riya", "changes", "undo", cid]) == 0
    assert "Undone" in capsys.readouterr().out
    assert cli_ext.dispatch(["riya", "changes", "undo", cid]) == 1
    assert cli_ext.dispatch(["riya", "changes", "undo", "nope"]) == 1


def test_confirm_prompt_shows_the_before_and_after_preview(monkeypatch, capsys):
    tool = type("T", (), {"name": "demo.w_update", "preview": lambda self, args: "PATCH /w/1\n  name: 'a' -> 'b'"})()
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")

    assert cli_ext.cli_confirm(tool, {"id": 1}) is False
    assert "name: 'a' -> 'b'" in capsys.readouterr().out


def test_ui_and_mcp_commands_have_usage(capsys):
    assert cli_ext.dispatch(["riya", "mcp"]) == 2
    assert cli_ext.dispatch(["riya", "ui", "--no-open"]) == 1
    assert "daemon is not running" in capsys.readouterr().out


def test_new_subcommands_are_registered_everywhere():
    from riya.core.help_data import help_data
    from riya.core.registry import commands

    for name in ("secrets", "approvals", "changes", "auto", "devices", "mcp", "ui"):
        assert name in cli_ext.SUBCOMMANDS and name in cli_ext.HANDLERS and name in commands and name in help_data
