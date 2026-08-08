import pytest

from jarvis.plugins.api import Plugin, PluginContext, Command
from jarvis.plugins.loader import PluginLoader
from jarvis.plugins.registry import (
    is_enabled,
    is_installed,
    get_installed_version,
    load_registry,
    save_registry,
)
from jarvis.core.registry import commands

# ============================================================
# Helpers
# ============================================================

def make_loader():
    command_registry = {}
    loader = PluginLoader(command_registry)
    loader.discover_and_load("jarvis.plugins.examples")
    return loader


def cleanup_plugin(name):
    registry = load_registry()
    registry["plugins"].pop(name, None)
    save_registry(registry)


@pytest.fixture(autouse=True)
def cleanup_test_plugins():

    original_commands = commands.copy()

    yield

    # Restore the command registry exactly as it was
    # before the test.
    commands.clear()
    commands.update(original_commands)

    registry = load_registry()

    for name in [
        "test-a",
        "test-b",
        "broken",
        "test-update",
        "test-rollback",
        "weather",
        "http",
    ]:
        registry["plugins"].pop(name, None)

    save_registry(registry)
# ============================================================
# Discovery
# ============================================================

def test_plugin_discovery():

    loader = make_loader()

    assert "weather" in loader.context.available_plugins
    assert "http" in loader.context.available_plugins
    assert "calculator" in loader.context.available_plugins


# ============================================================
# Install
# ============================================================

def test_plugin_install():

    loader = make_loader()

    cleanup_plugin("weather")

    success, message = loader.install("weather")

    print("INSTALL RESULT:", success, message)

    assert success is True
    assert is_installed("weather") is True


# ============================================================
# Enable
# ============================================================

def test_plugin_enable():

    loader = make_loader()

    cleanup_plugin("weather")

    success, _ = loader.install("weather")

    assert success is True

    # Install normally enables it in your current system.
    # Disable first so enable can be tested.

    success, _ = loader.disable("weather")

    assert success is True
    assert is_enabled("weather") is False

    success, _ = loader.enable("weather")

    assert success is True
    assert is_enabled("weather") is True


# ============================================================
# Disable
# ============================================================

def test_plugin_disable():

    loader = make_loader()

    cleanup_plugin("weather")

    success, _ = loader.install("weather")

    assert success is True

    success, _ = loader.disable("weather")

    assert success is True
    assert is_enabled("weather") is False


# ============================================================
# Command cleanup
# ============================================================

def test_disable_removes_commands():

    loader = make_loader()

    cleanup_plugin("weather")

    success, _ = loader.install("weather")

    assert success is True

    assert "weather" in loader.context.commands

    success, _ = loader.disable("weather")

    assert success is True

    assert "weather" not in loader.context.commands


# ============================================================
# Re-enable does not duplicate commands
# ============================================================

def test_enable_does_not_duplicate_commands():

    loader = make_loader()

    cleanup_plugin("weather")

    success, _ = loader.install("weather")

    assert success is True

    loader.disable("weather")

    success, _ = loader.enable("weather")

    assert success is True

    assert "weather" in loader.context.commands

    # Enabling again must fail cleanly
    success, _ = loader.enable("weather")

    assert success is False


# ============================================================
# Uninstall
# ============================================================

def test_plugin_uninstall():

    loader = make_loader()

    cleanup_plugin("weather")

    success, _ = loader.install("weather")

    assert success is True

    success, _ = loader.uninstall("weather")

    assert success is True

    assert is_installed("weather") is False


# ============================================================
# Uninstall removes commands
# ============================================================

def test_uninstall_removes_commands():

    loader = make_loader()

    cleanup_plugin("weather")

    success, _ = loader.install("weather")

    assert success is True

    assert "weather" in loader.context.commands

    success, _ = loader.uninstall("weather")

    assert success is True

    assert "weather" not in loader.context.commands


# ============================================================
# Dependency blocking
# ============================================================

def test_dependency_blocks_uninstall():

    loader = make_loader()

    cleanup_plugin("weather")
    cleanup_plugin("http")

    success, _ = loader.install("http")
    assert success is True

    success, _ = loader.install("weather")
    assert success is True

    success, message = loader.uninstall("http")

    assert success is False
    assert "weather" in message


# ============================================================
# Dependency auto-install
# ============================================================

def test_dependency_auto_install():

    loader = make_loader()

    cleanup_plugin("weather")
    cleanup_plugin("http")

    success, _ = loader.install("weather")

    assert success is True

    assert is_installed("weather") is True
    assert is_installed("http") is True


# ============================================================
# Dependency version
# ============================================================

def test_dependency_is_recorded():

    loader = make_loader()

    cleanup_plugin("weather")
    cleanup_plugin("http")

    success, _ = loader.install("weather")

    assert success is True

    version = get_installed_version("http")

    assert version is not None


# ============================================================
# Circular dependency
# ============================================================

def test_circular_dependency():
    cleanup_plugin("test-a")    
    cleanup_plugin("test-b")
    loader = PluginLoader()

    class PluginA(Plugin):

        @property
        def name(self):
            return "test-a"

        @property
        def version(self):
            return "1.0.0"

        @property
        def description(self):
            return "Test A"

        @property
        def dependencies(self):
            return ["test-b"]

        def setup(self, context):
            pass

    class PluginB(Plugin):

        @property
        def name(self):
            return "test-b"

        @property
        def version(self):
            return "1.0.0"

        @property
        def description(self):
            return "Test B"

        @property
        def dependencies(self):
            return ["test-a"]

        def setup(self, context):
            pass

    loader.context.available_plugins = {
        "test-a": PluginA,
        "test-b": PluginB,
    }

    success, message = loader.install("test-a")

    assert success is False
    assert "Circular dependency" in message


# ============================================================
# Missing dependency
# ============================================================

def test_missing_dependency():

    loader = PluginLoader()

    class BrokenPlugin(Plugin):

        @property
        def name(self):
            return "broken"

        @property
        def version(self):
            return "1.0.0"

        @property
        def description(self):
            return "Broken plugin"

        @property
        def dependencies(self):
            return ["does-not-exist"]

        def setup(self, context):
            pass

    loader.context.available_plugins = {
        "broken": BrokenPlugin,
    }

    success, message = loader.install("broken")

    assert success is False
    assert "does-not-exist" in message


# ============================================================
# Update - already current
# ============================================================

def test_update_when_current():

    loader = make_loader()

    cleanup_plugin("weather")

    success, _ = loader.install("weather")

    assert success is True

    success, message = loader.update("weather")

    assert success is False
    assert "already up to date" in message


# ============================================================
# Update success
# ============================================================

def test_update_success():

    loader = PluginLoader()

    class OldPlugin(Plugin):

        @property
        def name(self):
            return "test-update"

        @property
        def version(self):
            return "1.0.0"

        @property
        def description(self):
            return "Old plugin"

        def setup(self, context):
            context.register_command(
                Command(
                    name="test-update-command",
                    description="Test",
                    usage="test-update-command",
                    handler=lambda args: "ok",
                )
            )

    class NewPlugin(Plugin):

        @property
        def name(self):
            return "test-update"

        @property
        def version(self):
            return "2.0.0"

        @property
        def description(self):
            return "New plugin"

        def setup(self, context):
            context.register_command(
                Command(
                    name="test-update-command",
                    description="Test",
                    usage="test-update-command",
                    handler=lambda args: "new",
                )
            )

    loader.context.available_plugins = {
        "test-update": NewPlugin,
    }

    registry = load_registry()

    registry["plugins"]["test-update"] = {
        "version": "1.0.0",
        "installed": True,
        "enabled": True,
    }

    save_registry(registry)

    old_plugin = OldPlugin()

    old_plugin.setup(loader.context)

    loader.plugins["test-update"] = old_plugin

    success, _ = loader.update("test-update")

    assert success is True

    assert (
        get_installed_version("test-update")
        == "2.0.0"
    )


# ============================================================
# Update rollback
# ============================================================

def test_update_rollback():

    loader = PluginLoader()

    class OldPlugin(Plugin):

        @property
        def name(self):
            return "test-rollback"

        @property
        def version(self):
            return "1.0.0"

        @property
        def description(self):
            return "Old plugin"

        def setup(self, context):
            context.register_command(
                Command(
                    name="rollback-command",
                    description="Test",
                    usage="rollback-command",
                    handler=lambda args: "old",
                )
            )

        def shutdown(self):
            pass

    class BrokenNewPlugin(Plugin):

        @property
        def name(self):
            return "test-rollback"

        @property
        def version(self):
            return "2.0.0"

        @property
        def description(self):
            return "Broken new plugin"

        def setup(self, context):
            raise RuntimeError(
                "TEST UPDATE FAILURE"
            )

    loader.context.available_plugins = {
        "test-rollback": BrokenNewPlugin,
    }

    registry = load_registry()

    registry["plugins"]["test-rollback"] = {
        "version": "1.0.0",
        "installed": True,
        "enabled": True,
    }

    save_registry(registry)

    old_plugin = OldPlugin()

    old_plugin.setup(loader.context)

    loader.plugins["test-rollback"] = old_plugin

    success, message = loader.update(
        "test-rollback"
    )

    assert success is False

    assert "Rolled back" in message

    assert (
        get_installed_version("test-rollback")
        == "1.0.0"
    )

    assert (
        "rollback-command"
        in loader.context.commands
    )

    assert (
        loader.plugins["test-rollback"]
        is old_plugin
    )
    loader.context.unregister_plugin_commands(old_plugin)

# ============================================================
# Validation
# ============================================================

def test_plugin_validation():

    from jarvis.plugins.api import validate_plugin

    loader = make_loader()

    plugin_class = (
        loader.context.available_plugins["weather"]
    )

    plugin = plugin_class()

    errors = validate_plugin(plugin)

    assert errors == []