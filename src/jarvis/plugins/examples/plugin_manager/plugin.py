from jarvis.plugins.api import Plugin, PluginContext, Command
# from jarvis.plugins.registry import install, remove
from jarvis.plugins.registry import (
    is_enabled,
    set_enabled,
)

class PluginManagerPlugin(Plugin):

    @property
    def name(self) -> str:
        return "plugin-manager"

    @property
    def version(self) -> str:
        return "0.1.0"

    @property
    def description(self) -> str:
        return "Manage JARVIS plugins."

    def setup(self, context: PluginContext):

        self.context = context

        context.register_command(
            Command(
                name="plugin-install",
                description="Install a JARVIS plugin.",
                usage="plugin-install <name>",
                handler=self.plugin_install,
            )
        )

        context.register_command(
            Command(
                name="plugin-remove",
                description="Remove a JARVIS plugin.",
                usage="plugin-remove <name>",
                handler=self.plugin_remove,
            )
        )
        context.register_command(
            Command(
                name="plugin-list",
                description="List available JARVIS plugins.",
                usage="plugin-list",
                handler=self.plugin_list,
            )
        )

    def plugin_install(self, args):

        if not args:
            print("Usage: plugin-install <name>")
            return

        name = args[0]

        success, message = install(name)

        print(message)

    def plugin_remove(self, args):

        if not args:
            print("Usage: plugin-remove <name>")
            return

        name = args[0]

        success, message = remove(name)

        print(message)

    def plugin_list(self, args):

        print("Plugins:")
        print()

        for name in sorted(self.context.plugins):

            if is_enabled(name):
                status = "enabled"
            else:
                status = "disabled"

            print(f"{status:10} {name}")