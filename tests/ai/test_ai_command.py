import pytest

from riya.commands.ai import ai_command
from riya.ai.api import reset_state


def test_ai_command_stats_no_args(capsys):
    reset_state()
    ai_command([])

    out = capsys.readouterr().out
    assert "AI Status" in out
    assert "Stored models:" in out


def test_ai_command_stats_with_stats_arg(capsys):
    reset_state()
    ai_command(["stats"])

    out = capsys.readouterr().out
    assert "AI Status" in out
