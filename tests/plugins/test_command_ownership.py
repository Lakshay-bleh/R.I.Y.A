from jarvis.plugins.api import Plugin, Command
from jarvis.plugins.loader import PluginLoader


class PluginA(Plugin):

    @property
    def name(self):
        return "plugin-a"

    @property
    def version(self):
        return "1.0.0"

    @property
    def description(self):
        return "Plugin A"

    def setup(self, context):

        context.register_command(
            Command(
                name="command-a",
                description="Command A",
                usage="command-a",
                handler=lambda args: "a",
            ),
            plugin=self,
        )


class PluginB(Plugin):

    @property
    def name(self):
        return "plugin-b"

    @property
    def version(self):
        return "1.0.0"

    @property
    def description(self):
        return "Plugin B"

    def setup(self, context):

        context.register_command(
            Command(
                name="command-b",
                description="Command B",
                usage="command-b",
                handler=lambda args: "b",
            ),
            plugin=self,
        )


def make_loader():

    loader = PluginLoader()

    loader.context.commands = {}
    loader.context.command_owners = {}

    loader.context.available_plugins = {
        "plugin-a": PluginA,
        "plugin-b": PluginB,
    }

    return loader


def test_plugin_command_ownership():

    loader = make_loader()

    plugin_a = PluginA()
    plugin_b = PluginB()

    plugin_a.setup(loader.context)
    plugin_b.setup(loader.context)

    loader.plugins["plugin-a"] = plugin_a
    loader.plugins["plugin-b"] = plugin_b

    assert "command-a" in loader.context.commands
    assert "command-b" in loader.context.commands

    assert (
        loader.context.command_owners["command-a"]
        is plugin_a
    )

    assert (
        loader.context.command_owners["command-b"]
        is plugin_b
    )


def test_unregister_only_plugin_commands():

    loader = make_loader()

    plugin_a = PluginA()
    plugin_b = PluginB()

    plugin_a.setup(loader.context)
    plugin_b.setup(loader.context)

    loader.context.unregister_plugin_commands(
        plugin_a
    )

    assert "command-a" not in loader.context.commands
    assert "command-b" in loader.context.commands

    assert "command-a" not in loader.context.command_owners
    assert (
        loader.context.command_owners["command-b"]
        is plugin_b
    )


def test_plugin_b_commands_survive_plugin_a_removal():

    loader = make_loader()

    plugin_a = PluginA()
    plugin_b = PluginB()

    plugin_a.setup(loader.context)
    plugin_b.setup(loader.context)

    loader.context.unregister_plugin_commands(
        plugin_b
    )

    assert "command-a" in loader.context.commands
    assert "command-b" not in loader.context.commands


def test_lambda_command_is_owned_by_plugin():

    loader = make_loader()

    plugin_a = PluginA()

    plugin_a.setup(loader.context)

    owner = loader.context.command_owners.get(
        "command-a"
    )

    assert owner is plugin_a