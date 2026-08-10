"""v0.6: the pieces that make workspace a standalone subsystem.

Covers what test_v06_complete.py does not: layout, workspace-local config and
environment, the packages binding, `init`, and the CLI.
"""

import json

import pytest

from riya.workspace import (
    Workspace,
    WorkspaceManager,
    config as ws_config,
    environment as ws_env,
    layout,
    packages as ws_packages,
    registry,
)


@pytest.fixture
def riya_home(tmp_path, monkeypatch):
    """Isolate the workspace registry from the real ~/.riya."""

    home = tmp_path / "home"
    home.mkdir()

    monkeypatch.setattr(registry, "RIYA_DIR", home)
    monkeypatch.setattr(registry, "REGISTRY_FILE", home / "workspaces.json")
    monkeypatch.setattr(registry, "WORKSPACE_DIR", home / "workspaces")

    return home


@pytest.fixture
def manager():
    return WorkspaceManager()


@pytest.fixture
def workspace(riya_home, manager, tmp_path):
    root = tmp_path / "proj"

    ok, message = manager.create(
        Workspace(name="proj", path=str(root), description="demo")
    )

    assert ok, message

    return "proj", root


# =====================================================
# Boundaries
# =====================================================

def test_workspace_does_not_live_in_plugins():
    """The workspace subsystem must not be an example plugin.

    Core code (prompt, config resolution, cd) depends on it, so it cannot sit
    somewhere a user is free to uninstall.
    """

    import riya.plugins.examples as examples
    from pathlib import Path

    assert not (Path(examples.__file__).parent / "workspace").exists()


def test_core_does_not_import_workspace_from_plugins():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "src" / "riya"

    offenders = [
        str(p.relative_to(root))
        for p in root.rglob("*.py")
        if "plugins/examples/workspace" in p.read_text(encoding="utf-8")
    ]

    assert offenders == [], (
        f"these modules still reach into the workspace plugin: {offenders}"
    )


def test_workspace_does_not_reimplement_packages():
    """Workspace binds to a riya.packages environment; it owns no package state."""

    source = (
        __import__("riya.workspace.packages", fromlist=["x"]).__file__
    )

    text = open(source, encoding="utf-8").read()

    assert "from riya.packages import environments" in text


# =====================================================
# Layout
# =====================================================

def test_standard_directories_are_created(workspace):
    _, root = workspace

    for name in layout.STANDARD_DIRS:
        assert (root / name).is_dir()

    assert layout.state_dir(root).is_dir()
    assert layout.packages_dir(root).is_dir()


def test_marker_identifies_the_root(workspace):
    _, root = workspace

    assert layout.is_workspace_root(root)
    assert not layout.is_workspace_root(root / "src")


def test_find_workspace_root_walks_upwards(workspace):
    _, root = workspace

    nested = root / "src" / "deep" / "deeper"
    nested.mkdir(parents=True)

    assert layout.find_workspace_root(nested) == root.resolve()


def test_find_workspace_root_returns_none_outside(tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()

    assert layout.find_workspace_root(outside) is None


def test_resource_path_resolves_inside(workspace):
    _, root = workspace

    assert layout.resource_path(root, "src", "main.py") == (
        root.resolve() / "src" / "main.py"
    )


def test_resource_path_refuses_to_escape(workspace):
    _, root = workspace

    with pytest.raises(ValueError):
        layout.resource_path(root, "..", "..", "etc", "passwd")


# =====================================================
# Workspace-local configuration
# =====================================================

def test_config_round_trip(workspace):
    name, root = workspace

    ok, message = ws_config.set_config(name, "editor", "vim")
    assert ok, message

    ok, value = ws_config.get_config(name, "editor")
    assert ok and value == "vim"

    assert layout.config_file(root).is_file()


def test_config_is_stored_in_the_workspace(workspace):
    name, root = workspace

    ws_config.set_config(name, "editor", "vim")

    data = json.loads(layout.config_file(root).read_text(encoding="utf-8"))

    assert data == {"editor": "vim"}


def test_config_missing_key(workspace):
    name, _ = workspace

    ok, message = ws_config.get_config(name, "nope")

    assert not ok
    assert "not found" in message


def test_config_for_unknown_workspace(riya_home):
    ok, message = ws_config.get_config("ghost", "editor")

    assert not ok
    assert "does not exist" in message


def test_config_reset_key(workspace):
    name, _ = workspace

    ws_config.set_config(name, "a", 1)
    ws_config.set_config(name, "b", 2)
    ws_config.reset_key(name, "a")

    ok, data = ws_config.load_config(name)

    assert ok and data == {"b": 2}


def test_config_rejects_invalid_json(workspace):
    name, root = workspace

    layout.config_file(root).write_text("{not json", encoding="utf-8")

    ok, message = ws_config.load_config(name)

    assert not ok
    assert "invalid JSON" in message


# =====================================================
# Workspace-local environment
# =====================================================

def test_environment_round_trip(workspace):
    name, root = workspace

    ok, message = ws_env.set_variable(name, "API_URL", "http://x")
    assert ok, message

    ok, value = ws_env.get_variable(name, "API_URL")
    assert ok and value == "http://x"

    assert layout.environment_file(root).is_file()


def test_environment_listing(workspace):
    name, _ = workspace

    ws_env.set_variable(name, "B", "2")
    ws_env.set_variable(name, "A", "1")

    ok, listing = ws_env.list_variables(name)

    assert ok
    assert listing == "A=1\nB=2"


def test_environment_unset_and_reset(workspace):
    name, _ = workspace

    ws_env.set_variable(name, "A", "1")
    ws_env.unset_variable(name, "A")

    ok, listing = ws_env.list_variables(name)
    assert "No environment variables" in listing

    ws_env.set_variable(name, "B", "2")
    ws_env.reset_environment(name)

    assert ws_env.as_dict(name) == {}


def test_environment_rejects_empty_name(workspace):
    name, _ = workspace

    ok, message = ws_env.set_variable(name, "   ", "x")

    assert not ok
    assert "cannot be empty" in message


def test_environment_is_separate_from_global(workspace):
    name, _ = workspace

    ws_env.set_variable(name, "SCOPED", "workspace-only")

    from riya.core import environment as global_env

    assert "SCOPED" not in getattr(global_env, "environment", {})


# =====================================================
# Workspace-local packages
# =====================================================

def test_package_environment_name_is_derived(workspace):
    name, _ = workspace

    assert ws_packages.environment_name(name) == "workspace-proj"


def test_package_environment_for_unknown_workspace(riya_home):
    ok, message = ws_packages.status("ghost")

    assert not ok
    assert "does not exist" in message


def test_package_status_before_init(workspace):
    name, _ = workspace

    ok, message = ws_packages.status(name)

    assert ok
    assert "No package environment yet" in message


# =====================================================
# init (adopting an existing directory)
# =====================================================

def test_init_adopts_an_existing_directory(riya_home, manager, tmp_path):
    existing = tmp_path / "legacy"
    existing.mkdir()
    (existing / "main.py").write_text("print('hi')\n", encoding="utf-8")

    ok, message = manager.init("legacy", path=str(existing))

    assert ok, message
    assert layout.is_workspace_root(existing)
    # Existing files must survive being adopted.
    assert (existing / "main.py").read_text(encoding="utf-8") == "print('hi')\n"


def test_init_registers_the_workspace(riya_home, manager, tmp_path):
    existing = tmp_path / "legacy"
    existing.mkdir()

    manager.init("legacy", path=str(existing))

    assert registry.workspace_exists("legacy")


def test_init_refuses_a_missing_directory(riya_home, manager, tmp_path):
    ok, message = manager.init("ghost", path=str(tmp_path / "nope"))

    assert not ok
    assert "does not exist" in message


def test_init_refuses_a_duplicate_name(riya_home, manager, tmp_path, workspace):
    other = tmp_path / "other"
    other.mkdir()

    ok, message = manager.init("proj", path=str(other))

    assert not ok
    assert "already exists" in message


# =====================================================
# Per-workspace directory memory
# =====================================================

def test_directory_defaults_to_root(workspace):
    name, root = workspace

    assert registry.get_workspace_directory(name) == root.resolve()


def test_directory_is_remembered(workspace):
    name, root = workspace

    ok, message = registry.set_workspace_directory(name, root / "src")
    assert ok, message

    assert registry.get_workspace_directory(name) == (root / "src").resolve()


def test_directory_outside_workspace_is_refused(workspace, tmp_path):
    name, _ = workspace

    ok, message = registry.set_workspace_directory(name, tmp_path)

    assert not ok
    assert "outside workspace" in message


def test_deleted_directory_falls_back_to_root(workspace):
    name, root = workspace

    target = root / "src"
    registry.set_workspace_directory(name, target)
    target.rmdir()

    assert registry.get_workspace_directory(name) == root.resolve()


# =====================================================
# CLI
# =====================================================

def run(capsys, *args):
    from riya.commands.workspace import workspace_command

    workspace_command(list(args))

    return capsys.readouterr().out


def test_cli_is_registered():
    from riya.core.registry import commands

    assert "workspace" in commands


def test_cli_has_a_help_entry():
    from riya.core.help_data import help_data

    assert "workspace" in help_data


def test_cli_usage_when_empty(riya_home, capsys):
    assert "workspace create" in run(capsys)


def test_cli_lifecycle(riya_home, capsys, tmp_path):
    root = tmp_path / "cliproj"

    assert "created" in run(capsys, "create", "cliproj", str(root))
    assert "cliproj" in run(capsys, "list")
    assert "opened" in run(capsys, "open", "cliproj")
    assert "cliproj" in run(capsys, "current")
    assert "closed" in run(capsys, "close")


def test_cli_config_and_env(riya_home, capsys, tmp_path):
    root = tmp_path / "cliproj"

    run(capsys, "create", "cliproj", str(root))
    run(capsys, "open", "cliproj")

    run(capsys, "config", "editor", "vim")
    assert "vim" in run(capsys, "config", "editor")

    run(capsys, "env", "API", "http://x")
    assert "API=http://x" in run(capsys, "env")


def test_cli_config_requires_an_open_workspace(riya_home, capsys):
    assert "No workspace is open" in run(capsys, "config")


def test_cli_unknown_subcommand(riya_home, capsys):
    assert "unknown command" in run(capsys, "frobnicate")
