"""Tests for no-code (manifest) plugins and the plugin wizard."""

import json

import pytest

from jarvis.plugins import discovery, manifest, user_plugin, wizard


@pytest.fixture
def plugin_home(tmp_path, monkeypatch):
    """Point every USER_PLUGIN_DIR reference at a temp dir.

    The constant is imported by value into several modules, so each binding
    has to be patched independently.
    """

    root = tmp_path / "plugins"
    root.mkdir()

    for module in (user_plugin, wizard, discovery):
        monkeypatch.setattr(module, "USER_PLUGIN_DIR", root, raising=False)

    return root


def scripted(answers):
    """A prompt() stand-in that replays answers in order."""

    queue = list(answers)

    def prompt(_question=""):
        if not queue:
            raise AssertionError("wizard asked more questions than expected")
        return queue.pop(0)

    return prompt


# =====================================================
# Packaging
# =====================================================

def test_every_plugin_package_has_an_init_file():
    """Guards a PyInstaller packaging bug.

    jarvis.plugins.examples had no __init__.py, so it was a namespace
    package. PyInstaller cannot collect those, and the shipped binary lost
    the entire plugin system while --version still passed.
    """

    import jarvis.plugins
    from pathlib import Path

    root = Path(jarvis.plugins.__file__).parent

    missing = [
        str(directory.relative_to(root))
        for directory in root.rglob("*")
        if directory.is_dir()
        and directory.name != "__pycache__"
        and not (directory / "__init__.py").exists()
    ]

    assert missing == [], (
        f"These plugin directories are namespace packages and will be "
        f"dropped from the built binary: {missing}"
    )


# =====================================================
# Placeholders
# =====================================================

def test_substitute_positional_and_all():
    assert manifest.substitute("Hi {1}!", ["Ana"]) == "Hi Ana!"
    assert manifest.substitute("{1}+{2}", ["a", "b"]) == "a+b"
    assert manifest.substitute("all: {*}", ["a", "b"]) == "all: a b"


def test_substitute_missing_argument_is_empty():
    assert manifest.substitute("Hi {1}!", []) == "Hi !"
    assert manifest.substitute("{9}", ["a"]) == ""


def test_substitute_named_variable():
    assert manifest.substitute("Hi {who}", [], {"who": "Ana"}) == "Hi Ana"


def test_substitute_leaves_literal_braces_alone():
    # A user typing JSON or code in a 'say' step must not crash the plugin.
    assert manifest.substitute("{}", []) == ""
    assert manifest.substitute("a { b", []) == "a { b"
    assert manifest.substitute("{unknown}", []) == ""


# =====================================================
# Validation
# =====================================================

def test_valid_manifest_passes():
    ok, errors = manifest.validate_manifest({
        "name": "greet",
        "version": "1.0.0",
        "description": "d",
        "commands": [
            {"name": "greet", "steps": [{"action": "say", "value": "hi"}]}
        ],
    })
    assert ok, errors


@pytest.mark.parametrize("data, expected", [
    ({}, "name"),
    ({"name": "x"}, "command"),
    ({"name": "x", "commands": []}, "command"),
    ({"name": "x", "commands": [{"name": "c", "steps": []}]}, "step"),
    (
        {"name": "x", "commands": [
            {"name": "c", "steps": [{"action": "nope", "value": "v"}]}
        ]},
        "unknown action",
    ),
    (
        {"name": "x", "commands": [
            {"name": "a b", "steps": [{"action": "say", "value": "v"}]}
        ]},
        "spaces",
    ),
])
def test_invalid_manifests_are_rejected(data, expected):
    ok, errors = manifest.validate_manifest(data)
    assert not ok
    assert any(expected in error.lower() for error in errors), errors


def test_ask_step_requires_save_as():
    ok, errors = manifest.validate_manifest({
        "name": "x",
        "commands": [
            {"name": "c", "steps": [{"action": "ask", "value": "Who?"}]}
        ],
    })
    assert not ok
    assert any("save_as" in error for error in errors)


def test_duplicate_command_names_rejected():
    ok, errors = manifest.validate_manifest({
        "name": "x",
        "commands": [
            {"name": "c", "steps": [{"action": "say", "value": "1"}]},
            {"name": "c", "steps": [{"action": "say", "value": "2"}]},
        ],
    })
    assert not ok
    assert any("twice" in error for error in errors)


# =====================================================
# Step execution
# =====================================================

def test_say_step_uses_arguments():
    steps = [{"action": "say", "value": "Hello, {1}!"}]
    assert manifest.run_steps(steps, ["Ana"]) == "Hello, Ana!"


def test_ask_step_answer_is_reusable():
    steps = [
        {"action": "ask", "value": "Name?", "save_as": "who"},
        {"action": "say", "value": "Hi {who}"},
    ]
    assert manifest.run_steps(steps, [], prompt=scripted(["Ana"])) == "Hi Ana"


def test_run_step_executes_program():
    steps = [{"action": "run", "value": "echo hello"}]
    assert "hello" in manifest.run_steps(steps, [])


def test_run_step_reports_missing_program():
    steps = [{"action": "run", "value": "definitely-not-a-real-binary-xyz"}]
    assert "not found" in manifest.run_steps(steps, []).lower()


def test_run_step_does_not_use_a_shell(tmp_path):
    # A user-supplied argument containing shell metacharacters must be passed
    # through literally, never interpreted.
    canary = tmp_path / "pwned"

    steps = [{"action": "run", "value": "echo {1}"}]
    output = manifest.run_steps(steps, [f"a; touch {canary}"])

    assert "a; touch" in output
    assert not canary.exists()


def test_multiple_steps_are_joined():
    steps = [
        {"action": "say", "value": "one"},
        {"action": "say", "value": "two"},
    ]
    assert manifest.run_steps(steps, []) == "one\ntwo"


# =====================================================
# Manifest -> Plugin class
# =====================================================

def test_build_plugin_class_produces_a_real_plugin():
    from jarvis.plugins.api import Plugin, validate_plugin

    data = {
        "name": "greet",
        "version": "2.0.0",
        "description": "Greetings.",
        "commands": [
            {"name": "greet", "steps": [{"action": "say", "value": "hi {1}"}]}
        ],
    }

    plugin_class = manifest.build_plugin_class(data)
    plugin = plugin_class()

    assert issubclass(plugin_class, Plugin)
    assert plugin.name == "greet"
    assert plugin.version == "2.0.0"
    assert plugin.description == "Greetings."
    # The loader validates every plugin it loads; a manifest plugin must pass.
    assert validate_plugin(plugin) == []


def test_built_plugin_registers_working_commands():
    from jarvis.plugins.api import PluginContext

    data = {
        "name": "greet",
        "commands": [
            {"name": "greet", "steps": [{"action": "say", "value": "hi {1}"}]}
        ],
    }

    commands = {}
    context = PluginContext(commands)

    plugin = manifest.build_plugin_class(data)()
    plugin.setup(context)

    assert "greet" in commands
    assert commands["greet"](["Ana"]) == "hi Ana"


def test_manifest_plugin_commands_can_be_unregistered():
    # Regression: loader.disable() matched handler.__self__, which is absent
    # on the plain functions manifest plugins register, so disabling left the
    # commands behind.
    from jarvis.plugins.api import PluginContext

    data = {
        "name": "t",
        "commands": [{"name": "tcmd", "steps": [{"action": "say", "value": "x"}]}],
    }

    plugin = manifest.build_plugin_class(data)()
    context = PluginContext({})
    plugin.setup(context)

    assert context.command_owners["tcmd"] is plugin
    assert context.unregister_plugin_commands(plugin) == ["tcmd"]
    assert "tcmd" not in context.commands


def test_manifest_plugin_survives_a_disable_enable_cycle():
    # This is what plugin-reload does after an edit; it used to raise
    # "Command 'tcmd' is already registered".
    from jarvis.plugins.api import PluginContext

    data = {
        "name": "t",
        "commands": [{"name": "tcmd", "steps": [{"action": "say", "value": "x"}]}],
    }

    plugin_class = manifest.build_plugin_class(data)
    context = PluginContext({})

    first = plugin_class()
    first.setup(context)
    context.unregister_plugin_commands(first)

    second = plugin_class()
    second.setup(context)  # must not raise

    assert "tcmd" in context.commands


def test_reloaded_manifest_picks_up_a_new_command(plugin_home):
    from jarvis.plugins.api import PluginContext

    wizard.run_wizard(prompt=scripted([
        "tools", "d", "one", "d", "one", "1", "1", "n", "n", "y",
    ]))

    context = PluginContext({})

    first = discovery.discover_user_plugins()[0]()
    first.setup(context)

    assert set(context.commands) == {"one"}

    wizard.add_command_to_plugin(
        plugin_home / "tools",
        prompt=scripted(["two", "d", "two", "1", "2", "n"]),
    )

    # Reload: drop the old commands, re-read from disk, register again.
    context.unregister_plugin_commands(first)

    second = discovery.discover_user_plugins()[0]()
    second.setup(context)

    assert set(context.commands) == {"one", "two"}


# =====================================================
# Saving and discovery
# =====================================================

def test_save_refuses_invalid_manifest(plugin_home):
    ok, error = manifest.save_manifest(plugin_home / "bad", {"name": "bad"})
    assert not ok
    assert not (plugin_home / "bad" / "plugin.json").exists()


def test_discovery_finds_manifest_plugin(plugin_home):
    plugin_dir = plugin_home / "greet"
    plugin_dir.mkdir()

    (plugin_dir / "plugin.json").write_text(json.dumps({
        "name": "greet",
        "commands": [
            {"name": "greet", "steps": [{"action": "say", "value": "hi"}]}
        ],
    }))

    found = [cls() for cls in discovery.discover_user_plugins()]

    assert [p.name for p in found] == ["greet"]


def test_discovery_reports_broken_manifest_without_crashing(plugin_home, capsys):
    plugin_dir = plugin_home / "broken"
    plugin_dir.mkdir()
    (plugin_dir / "plugin.json").write_text("{not json")

    found = discovery.discover_user_plugins()

    assert found == []
    assert "broken" in capsys.readouterr().out


# =====================================================
# Wizard
# =====================================================

def test_wizard_builds_a_plugin_end_to_end(plugin_home):
    ok, message, name = wizard.run_wizard(
        prompt=scripted([
            "greet",            # plugin name
            "Greeting stuff",   # description
            "greet",            # command name
            "Greet someone",    # command description
            "greet <name>",     # usage
            "1",                # action: say
            "Hello, {1}!",      # text
            "n",                # another step?
            "n",                # another command?
            "y",                # save?
        ]),
    )

    assert ok, message
    assert name == "greet"

    data = json.loads((plugin_home / "greet" / "plugin.json").read_text())

    assert data["name"] == "greet"
    assert data["commands"][0]["steps"][0]["value"] == "Hello, {1}!"

    # No Python file is written - that is the whole point.
    assert not (plugin_home / "greet" / "plugin.py").exists()


def test_wizard_plugin_actually_runs(plugin_home):
    from jarvis.plugins.api import PluginContext

    wizard.run_wizard(prompt=scripted([
        "greet", "d", "greet", "d", "greet", "1", "Hello, {1}!", "n", "n", "y",
    ]))

    plugin_class = discovery.discover_user_plugins()[0]

    commands = {}
    plugin_class().setup(PluginContext(commands))

    assert commands["greet"](["Ana"]) == "Hello, Ana!"


def test_wizard_supports_multi_step_ask_flow(plugin_home):
    ok, _, _ = wizard.run_wizard(prompt=scripted([
        "survey", "d",
        "survey", "d", "survey",
        "4",                # action: ask
        "What is your name?",
        "who",
        "y",                # another step
        "1",                # action: say
        "Hello {who}",
        "n",                # another step?
        "n",                # another command?
        "y",                # save
    ]))

    assert ok

    data = json.loads((plugin_home / "survey" / "plugin.json").read_text())
    steps = data["commands"][0]["steps"]

    assert steps[0]["action"] == "ask"
    assert steps[0]["save_as"] == "who"
    assert steps[1]["value"] == "Hello {who}"


def test_wizard_rejects_duplicate_plugin_name(plugin_home):
    (plugin_home / "greet").mkdir()

    ok, message, _ = wizard.run_wizard(prompt=scripted([]), name="greet")

    assert not ok
    assert "already exists" in message


def test_wizard_declining_save_writes_nothing(plugin_home):
    ok, message, _ = wizard.run_wizard(prompt=scripted([
        "greet", "d", "greet", "d", "greet", "1", "hi", "n", "n",
        "n",  # do not save
    ]))

    assert not ok
    assert "Cancelled" in message
    assert not (plugin_home / "greet").exists()


def test_wizard_cancel_writes_nothing(plugin_home):
    def cancelling_prompt(_question=""):
        raise KeyboardInterrupt()

    ok, message, _ = wizard.run_wizard(prompt=cancelling_prompt)

    assert not ok
    assert "Cancelled" in message
    assert list(plugin_home.iterdir()) == []


def test_wizard_rejects_name_that_collides_with_a_builtin(plugin_home):
    # Regression: picking an existing command name let the plugin save but
    # then fail to load with "Command 'hello' is already registered", and the
    # built-in kept running instead.
    ok, _, _ = wizard.run_wizard(
        prompt=scripted([
            "greet", "d",
            "hello",          # collides - must be rejected
            "goodbye",        # retry with a free name
            "d", "goodbye", "1", "bye", "n", "n", "y",
        ]),
        reserved={"hello"},
    )

    assert ok

    data = json.loads((plugin_home / "greet" / "plugin.json").read_text())

    assert data["commands"][0]["name"] == "goodbye"


def test_existing_command_names_includes_core_commands():
    names = wizard.existing_command_names()

    assert "hello" in names
    assert "help" in names


def test_wizard_plugin_never_collides_with_live_registry(plugin_home):
    # The default reserved set must come from the real registry, so a plugin
    # built with defaults can always be registered.
    from jarvis.plugins.api import PluginContext
    from jarvis.core.registry import commands as core_commands

    wizard.run_wizard(prompt=scripted([
        "mine", "d", "mycommand", "d", "mycommand", "1", "hi", "n", "n", "y",
    ]))

    plugin_class = discovery.discover_user_plugins()[0]

    live = dict(core_commands)
    plugin_class().setup(PluginContext(live))

    assert "mycommand" in live


def test_add_command_to_existing_plugin(plugin_home):
    wizard.run_wizard(prompt=scripted([
        "tools", "d", "first", "d", "first", "1", "one", "n", "n", "y",
    ]))

    ok, message = wizard.add_command_to_plugin(
        plugin_home / "tools",
        prompt=scripted(["second", "d", "second", "1", "two", "n"]),
    )

    assert ok, message

    data = json.loads((plugin_home / "tools" / "plugin.json").read_text())

    assert [c["name"] for c in data["commands"]] == ["first", "second"]
