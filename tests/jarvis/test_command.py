from pathlib import Path

import pytest

from riya.commands import jarvis as command
from riya.core.help_data import help_data
from riya.core.registry import commands
from riya.jarvis import assistant
from riya.jarvis.brain import ScriptedBrain, Step, ToolCall


def test_commands_are_registered_and_documented():
    assert "jarvis" in commands and "ask" in commands
    assert "jarvis" in help_data and "ask" in help_data


def test_shell_wrappers_return_nothing_so_the_shell_prints_nothing(monkeypatch):
    monkeypatch.setattr(command, "jarvis_command", lambda args: 0)
    monkeypatch.setattr(command, "ask_command", lambda args: 0)

    assert command.jarvis_shell(["status"]) is None and command.ask_shell(["x"]) is None


def scripted(monkeypatch, steps):
    monkeypatch.setattr(assistant, "build_brain", lambda settings: ScriptedBrain(steps))
    monkeypatch.setattr(assistant, "make_memory", lambda: None)
    monkeypatch.setattr(command, "_build", lambda settings=None: assistant.Jarvis(
        settings or __import__("riya.jarvis.settings", fromlist=["x"]).load_settings(),
        brain=ScriptedBrain(steps), memory=None, out=lambda t: None))


def test_ask_runs_one_task_and_prints_the_answer(monkeypatch, capsys):
    scripted(monkeypatch, [
        Step(tool_calls=[ToolCall("1", "time.now", {})], stop="tool_use"),
        Step(text="It is Saturday."),
    ])

    assert command.ask_command(["what", "day", "is", "it"]) == 0

    out = capsys.readouterr().out

    assert "time.now" in out and "It is Saturday." in out


def test_ask_exit_code_reflects_failure(monkeypatch, capsys):
    scripted(monkeypatch, [Step(text="nope", stop="refusal")])

    assert command.ask_command(["x"]) == 1


def test_ask_without_a_brain_explains_instead_of_crashing(monkeypatch, capsys):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setattr("riya.ai.api.get_chat_service",
                        lambda: type("S", (), {"manager": type("M", (), {"active_model": None})()})())

    assert command.ask_command(["hello"]) == 1
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().out

    assert command.ask_command([]) == 2


def test_cli_dispatches_jarvis_and_ask(monkeypatch):
    import sys

    from riya import cli

    seen = []
    monkeypatch.setattr(command, "jarvis_command", lambda args: seen.append(("jarvis", args)) or 0)
    monkeypatch.setattr(command, "ask_command", lambda args: seen.append(("ask", args)) or 0)

    monkeypatch.setattr(sys, "argv", ["riya", "jarvis", "--voice"])
    assert cli.main() == 0
    monkeypatch.setattr(sys, "argv", ["riya", "ask", "do", "x"])
    assert cli.main() == 0

    assert seen == [("jarvis", ["--voice"]), ("ask", ["do", "x"])]


def test_config_command_roundtrip(capsys):
    command.config_command(["autonomy", "autonomous"])
    command.config_command(["autonomy"])
    command.config_command(["autonomy", "yolo"])
    command.config_command(["ha_token", "secret123"])
    command.config_command([])

    out = capsys.readouterr().out

    assert "autonomy saved." in out and "autonomous" in out and "Error:" in out
    assert "secret123" not in out and "********" in out


def test_remind_tasks_cancel(capsys):
    command.schedule_command("remind", ["in", "10m", "call", "mum"])
    command.schedule_command("remind", ["in", "10m"])
    command.schedule_command("tasks", [])

    out = capsys.readouterr().out

    assert "Scheduled:" in out and "What should I remind" in out and "call mum" in out

    task_id = out.split("Scheduled: ")[1].split()[0]
    command.schedule_command("cancel", [task_id])
    command.schedule_command("tasks", [])

    assert "Cancelled." in capsys.readouterr().out.replace("call mum", "")


def test_audit_view(capsys):
    from riya.jarvis.audit import AuditLog

    log = AuditLog()
    log.record("goal", goal="open the pod bay doors")
    log.record("tool", tool="home.secure", arguments={"x": 1}, success=False, approved="denied")
    command.show_audit([])

    out = capsys.readouterr().out

    assert "GOAL  open the pod bay doors" in out and "home.secure" in out and "FAILED" in out


def test_status_reports_missing_pieces(capsys):
    command.show_status()
    out = capsys.readouterr().out

    assert "Claude key" in out and "Smart home" in out and "********" not in out


def test_usage_for_unknown_subcommand(capsys):
    assert command.jarvis_command(["wat"]) == 2
    assert "Usage" in capsys.readouterr().out


def test_voice_mode_names_missing_packages(monkeypatch, capsys):
    from riya.jarvis import voice

    monkeypatch.setattr(voice, "voice_requirements", lambda: ["sounddevice"])
    command.run_voice()

    assert "pip install sounddevice" in capsys.readouterr().out


@pytest.mark.parametrize("system,needle", [
    ("linux", "riya.service"),
    ("mac", "com.riya.assistant.plist"),
    ("windows", "riya.cmd"),
])
def test_autostart_files(system, needle, tmp_path):
    path, content, enable = command.autostart_target(system, tmp_path, "/usr/bin/python3")

    assert str(path).endswith(needle)
    assert "--voice" in content and "riya" in content
    assert enable


def test_autostart_on_and_off(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    monkeypatch.setattr("riya.tools.builtin.desktop.current_os", lambda: "linux")

    command.autostart(["on"])
    unit = tmp_path / ".config/systemd/user/riya.service"

    assert unit.exists() and "ExecStart" in unit.read_text()
    assert "systemctl --user enable --now riya.service" in capsys.readouterr().out

    command.autostart(["off"])
    assert not unit.exists()
