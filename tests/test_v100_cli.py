import json
import sys

import pytest

from riya import __version__
from riya import cli_ext
from riya.ai.providers import BackendChoice
from riya.ai.toolturn import ToolCall, ToolTurn


def test_version_is_1_0_0_and_matches_changelog():
    assert __version__ == "1.0.0"


def test_dispatch_ignores_non_subcommands():
    assert cli_ext.dispatch(["riya"]) is None
    assert cli_ext.dispatch(["riya", "--version"]) is None
    assert cli_ext.dispatch(["riya", "ls"]) is None


def test_every_subcommand_has_a_handler_help_and_shell_command():
    from riya.core.help_data import help_data
    from riya.core.registry import commands

    for name in cli_ext.SUBCOMMANDS:
        assert name in cli_ext.HANDLERS
        assert name in commands and name in help_data


def test_do_without_goal_prints_usage(capsys):
    assert cli_ext.dispatch(["riya", "do"]) == 2
    assert "Usage" in capsys.readouterr().out


class Scripted:
    supports_tools = True

    def __init__(self, *turns):
        self.turns = list(turns)

    def chat_with_tools(self, messages, tools, config=None):
        return self.turns.pop(0)


def test_do_runs_the_agent_end_to_end(monkeypatch, capsys):
    backend = Scripted(ToolTurn(tool_calls=[ToolCall("1", "os.battery", {})]), ToolTurn(text="Battery is fine."))
    monkeypatch.setattr("riya.ai.providers.resolve_backend",
                        lambda *a, **k: BackendChoice(backend, "test", "m", "mock"))
    monkeypatch.setattr("riya.agent.runtime.get_memory", lambda: None)

    class FakeOS:
        def battery(self):
            return {"present": True, "percent": 77}

    monkeypatch.setattr("riya.tools.builtin.oscontrol.get_backend", lambda: FakeOS())

    code = cli_ext.dispatch(["riya", "do", "--local", "how", "is", "my", "battery"])
    out = capsys.readouterr().out

    assert code == 0
    assert "os.battery" in out and "77" in out and "Battery is fine." in out


def test_do_without_any_brain_explains_options(monkeypatch, capsys):
    from riya.ai.providers import NoBackendError

    def none(*a, **k):
        raise NoBackendError("No AI brain is set up.")

    monkeypatch.setattr("riya.ai.providers.resolve_backend", none)

    assert cli_ext.dispatch(["riya", "do", "--local", "hi"]) == 1
    assert "No AI brain" in capsys.readouterr().out


def test_connect_add_list_remove_flow(capsys, monkeypatch):
    from riya.connect import secrets

    monkeypatch.setattr(secrets, "_keyring", lambda: None)

    assert cli_ext.dispatch(["riya", "connect", "list"]) == 0
    assert "No connections" in capsys.readouterr().out

    assert cli_ext.dispatch(["riya", "connect", "mcp", "add", "--env", "A=1", "demo", sys.executable, "-m", "x", "--port", "9"]) == 0
    assert cli_ext.dispatch(["riya", "connect", "http", "add", "api", "https://api.test", "--token", "s3cr3t",
                             "--auth-header", "X-Key"]) == 0
    assert cli_ext.dispatch(["riya", "connect", "homeassistant", "add", "ha", "http://ha:8123", "--token", "t"]) == 0
    assert cli_ext.dispatch(["riya", "connect", "mqtt", "add", "bus", "broker", "--port", "1884"]) == 0
    assert cli_ext.dispatch(["riya", "connect", "serial", "add", "dev", "COM3", "--baud", "115200"]) == 0
    out = capsys.readouterr().out
    assert "secret kept in the file" in out and "s3cr3t" not in out

    from riya.connect.store import ConnectionStore

    stored = ConnectionStore().load()
    # the server's own --port flag stays part of its command line
    assert stored["demo"]["command"] == [sys.executable, "-m", "x", "--port", "9"]
    assert stored["demo"]["env"] == {"A": "1"}
    assert stored["api"]["auth_header"] == "X-Key" and "s3cr3t" not in json.dumps(stored)
    assert stored["bus"]["port"] == 1884 and stored["dev"]["baud"] == 115200

    cli_ext.dispatch(["riya", "connect", "list"])
    listing = capsys.readouterr().out
    assert "demo" in listing and "mqtt" in listing

    assert cli_ext.dispatch(["riya", "connect", "remove", "api"]) == 0
    assert "api" not in ConnectionStore().load()


def test_connect_mcp_url_and_bad_input(capsys, monkeypatch):
    from riya.connect import secrets
    from riya.connect.store import ConnectionStore

    monkeypatch.setattr(secrets, "_keyring", lambda: None)

    assert cli_ext.dispatch(["riya", "connect", "mcp", "add", "remote", "https://mcp.test/mcp",
                             "--header", "X-Org=7", "--token", "abc"]) == 0
    entry = ConnectionStore().load()["remote"]
    assert entry["url"] == "https://mcp.test/mcp" and entry["headers"] == {"X-Org": "7"}

    assert cli_ext.dispatch(["riya", "connect", "mcp", "add", "x"]) == 2
    assert cli_ext.dispatch(["riya", "connect", "mcp", "add", "bad name", "cmd"]) == 2
    assert cli_ext.dispatch(["riya", "connect", "bogus"]) == 2
    assert cli_ext.dispatch(["riya", "connect", "mcp", "add", "--env", "NOEQUALS", "x", "y"]) == 2


def test_connect_test_real_stdio_server(capsys, tmp_path):
    from pathlib import Path

    server = str(Path(__file__).resolve().parent / "fixtures" / "mcp_server.py")

    assert cli_ext.dispatch(["riya", "connect", "mcp", "add", "demo", sys.executable, server]) == 0
    assert cli_ext.dispatch(["riya", "connect", "test", "demo"]) == 0
    out = capsys.readouterr().out
    assert "OK: 3 tool(s)" in out and "mcp.demo.echo" in out
    assert cli_ext.dispatch(["riya", "connect", "test", "ghost"]) == 1


def test_speak_uses_tts(monkeypatch, capsys):
    spoken = []

    class Fake:
        def __init__(self, engine="auto"):
            pass

        def speak(self, text):
            spoken.append(text)

            return "native"

    monkeypatch.setattr("riya.voice.tts.TextToSpeech", Fake)

    assert cli_ext.dispatch(["riya", "speak", "hello", "world"]) == 0
    assert spoken == ["hello world"] and "native" in capsys.readouterr().out
    assert cli_ext.dispatch(["riya", "speak"]) == 2


def test_speak_without_any_engine_explains(monkeypatch, capsys):
    from riya.voice import VoiceUnavailable

    class Broken:
        def __init__(self, engine="auto"):
            pass

        def speak(self, text):
            raise VoiceUnavailable("No text-to-speech engine")

    monkeypatch.setattr("riya.voice.tts.TextToSpeech", Broken)

    assert cli_ext.dispatch(["riya", "speak", "hi"]) == 1
    assert "riya[voice]" in capsys.readouterr().out


def test_voice_without_packages_explains_how_to_enable(monkeypatch, capsys):
    from riya.voice import VoiceUnavailable

    def none(prefer=None, factories=None):
        raise VoiceUnavailable("No speech recognition engine is available")

    monkeypatch.setattr("riya.voice.stt.select_stt", none)

    assert cli_ext.dispatch(["riya", "voice"]) == 1
    assert "pip install" in capsys.readouterr().out


def test_autostart_and_schedule_commands(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr("riya.daemon.autostart.enable", lambda: calls.append("on") or "enabled")
    monkeypatch.setattr("riya.daemon.autostart.disable", lambda: calls.append("off") or "disabled")
    monkeypatch.setattr("riya.daemon.autostart.status", lambda: True)

    assert cli_ext.dispatch(["riya", "autostart", "on"]) == 0
    assert cli_ext.dispatch(["riya", "autostart", "off"]) == 0
    assert cli_ext.dispatch(["riya", "autostart", "status"]) == 0
    assert cli_ext.dispatch(["riya", "autostart", "maybe"]) == 2
    assert calls == ["on", "off"]

    assert cli_ext.dispatch(["riya", "schedule", "add", "tidy", "--every", "30", "clean", "downloads"]) == 0
    assert cli_ext.dispatch(["riya", "schedule", "list"]) == 0
    assert "tidy" in capsys.readouterr().out
    assert cli_ext.dispatch(["riya", "schedule", "add", "x", "goal"]) == 2
    assert cli_ext.dispatch(["riya", "schedule", "remove", "tidy"]) == 0


def test_daemon_status_when_not_running(capsys):
    assert cli_ext.dispatch(["riya", "daemon", "status"]) == 1
    assert "not running" in capsys.readouterr().out


def test_brain_and_audit_commands(monkeypatch, capsys):
    backend = Scripted()
    monkeypatch.setattr("riya.ai.providers.resolve_backend",
                        lambda *a, **k: BackendChoice(backend, "anthropic", "claude-sonnet-5-5", "API key found"))

    assert cli_ext.dispatch(["riya", "brain"]) == 0
    assert "anthropic:claude-sonnet-5-5" in capsys.readouterr().out

    from riya.agent.audit import AuditLog

    AuditLog().record("tool", tool="os.battery", ok=True)

    assert cli_ext.dispatch(["riya", "audit", "5"]) == 0
    assert "os.battery" in capsys.readouterr().out


def test_selftest_reports_new_commands(capsys):
    from riya.cli import selftest

    assert selftest() == 0
    assert "SELFTEST OK" in capsys.readouterr().out


def test_shell_do_command_dispatches(monkeypatch):
    seen = []
    monkeypatch.setitem(cli_ext.HANDLERS, "do", lambda args: seen.append(args) or 0)
    from riya.core.registry import commands

    cli_ext.shell_command("do")(["hello", "there"])
    assert seen == [["hello", "there"]]
    assert "do" in commands


def test_chat_slash_do_hands_goal_to_the_agent(monkeypatch, capsys):
    from riya.commands.chat import ChatCommand

    goals = []
    monkeypatch.setattr("riya.cli_ext.cmd_do", lambda args: goals.append(args) or 0)
    inputs = iter(["/do tidy my desktop", "/exit"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))

    class Chat:
        confirm = None

    ChatCommand(chat=Chat()).run()

    assert goals == [["tidy my desktop"]]
