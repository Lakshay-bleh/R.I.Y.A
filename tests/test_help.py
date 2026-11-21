"""Tests for `help` coverage and version/CHANGELOG consistency."""

import re
from pathlib import Path

import pytest

from riya.commands.help import _all_entries, help_menu
from riya.core.help_data import help_data
from riya.core.registry import command_info, commands


@pytest.fixture
def registered_plugin_command():
    """Register a plugin command the way PluginContext does, then clean up."""

    from riya.plugins.api import Command, PluginContext

    class FakePlugin:
        name = "demo"

    plugin = FakePlugin()
    context = PluginContext({})

    context.register_command(
        Command(
            name="demo-thing",
            description="Do the demo thing.",
            usage="demo-thing <x>",
            handler=lambda args=None: "ok",
        ),
        plugin=plugin,
    )

    yield "demo-thing"

    context.unregister_command("demo-thing")


def test_every_core_command_has_a_help_entry():
    # `note` shipped without one, so `help note` said "Unknown command".
    missing = sorted(name for name in commands if name not in help_data)

    assert missing == [], f"core commands with no help entry: {missing}"


def test_plugin_commands_appear_in_help(registered_plugin_command):
    # Regression: register_command kept only the handler and discarded the
    # description and usage, so no plugin command was documented anywhere.
    entries = _all_entries()

    assert registered_plugin_command in entries

    entry = entries[registered_plugin_command]

    assert entry["description"] == "Do the demo thing."
    assert entry["usage"] == "demo-thing <x>"
    assert entry["plugin"] == "demo"


def test_unregistering_removes_the_help_entry():
    from riya.plugins.api import Command, PluginContext

    context = PluginContext({})
    context.register_command(
        Command(
            name="temp-thing",
            description="d",
            usage="temp-thing",
            handler=lambda args=None: None,
        )
    )

    assert "temp-thing" in command_info

    context.unregister_command("temp-thing")

    assert "temp-thing" not in command_info
    assert "temp-thing" not in _all_entries()


def test_help_lists_each_category_once(capsys, registered_plugin_command):
    # The old loop only printed a heading when the category changed, so
    # "General" was printed twice.
    help_menu([])

    headings = [
        line
        for line in capsys.readouterr().out.splitlines()
        if line and not line.startswith(" ") and "  " not in line
        and not line.startswith("-") and line == line.strip()
    ]

    categories = [
        h for h in headings
        if h in {"General", "Configuration", "Environment", "Notes", "Shell"}
        or h.startswith("Plugin: ")
    ]

    assert len(categories) == len(set(categories)), (
        f"duplicate category headings: {categories}"
    )
    assert "Plugin: demo" in categories


def test_help_for_a_plugin_command(capsys, registered_plugin_command):
    help_menu([registered_plugin_command])

    out = capsys.readouterr().out

    assert "Do the demo thing." in out
    assert "demo-thing <x>" in out
    assert "demo plugin" in out


def test_help_for_unknown_command(capsys):
    help_menu(["definitely-not-a-command"])

    assert "Unknown command" in capsys.readouterr().out


def test_version_matches_changelog():
    from riya import __version__

    changelog = Path(__file__).resolve().parent.parent / "CHANGELOG.md"
    top = re.search(r"^# v([0-9][0-9.]*)", changelog.read_text(encoding="utf-8"), re.M)

    assert top, "CHANGELOG.md has no version heading"
    assert __version__ == top.group(1), (
        f"__version__ is {__version__} but the newest CHANGELOG entry is "
        f"v{top.group(1)}"
    )
