from jarvis.plugins.api import Plugin, PluginContext, Command

# from jarvis.plugins.dependencies import check_dependencies, find_dependents
from jarvis.plugins.registry import (
    is_enabled,
    is_installed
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
        self.loader = context.loader

        context.register_command(
            Command(
                name="plugin-list",
                description="List available JARVIS plugins.",
                usage="plugin-list",
                handler=self.plugin_list,
            )
        )

        context.register_command(
            Command(
                name="plugin-disable",
                description="Disable a JARVIS plugin.",
                usage="plugin-disable <name>",
                handler=self.plugin_disable,
            )
        )
        context.register_command(
            Command(
                name="plugin-install",
                description="Install a bundled JARVIS plugin.",
                usage="plugin-install <name>",
                handler=self.plugin_install,
            )
        )

        context.register_command(
            Command(
                name="plugin-uninstall",
                description="Uninstall a JARVIS plugin.",
                usage="plugin-uninstall <name>",
                handler=self.plugin_uninstall,
            )
        )
        context.register_command(
            Command(
                name="plugin-enable",
                description="Enable a JARVIS plugin.",
                usage="plugin-enable <name>",
                handler=self.plugin_enable,
            )
        )
        context.register_command(
            Command(
                name="plugin-info",
                description="Show detailed information about a JARVIS plugin.",
                usage="plugin-info <name>",
                handler=self.plugin_info,
            )
        )

    def plugin_list(self, args):

        print("Plugins:")
        print()

        for name in sorted(self.context.available_plugins):

            plugin_class = self.context.available_plugins[name]
            plugin = plugin_class()

            if not is_installed(name):
                status = "uninstalled"
            elif is_enabled(name):
                status = "enabled"
            else:
                status = "disabled"

            dependencies = plugin.dependencies

            if dependencies:
                dependency_text = ", ".join(dependencies)
                print(
                    f"{status:12} "
                    f"{name:18} "
                    f"depends on: {dependency_text}"
                )
            else:
                print(
                    f"{status:12} "
                    f"{name:18}"
                )

    def plugin_enable(self, args):

        if not args:
            print("Usage: plugin-enable <name>")
            return

        name = args[0]

        success, message = self.loader.enable(name)

        print(message)

    def plugin_disable(self, args):

        if not args:
            print("Usage: plugin-disable <name>")
            return

        name = args[0]

        success, message = self.loader.disable(name)

        print(message)

    def plugin_install(self, args):

        if not args:
            print("Usage: plugin-install <name>")
            return

        name = args[0]

        success, message = self.loader.install(name)

        print(message)

    def plugin_uninstall(self, args):

        if not args:
            print("Usage: plugin-uninstall <name>")
            return

        name = args[0]

        success, message = self.loader.uninstall(name)

        print(message)

    def plugin_info(self, args):

        if not args:
            print("Usage: plugin-info <name>")
            return

        name = args[0]

        plugin_class = self.context.available_plugins.get(name)

        if plugin_class is None:
            print(f"Plugin '{name}' not found.")
            return

        plugin = plugin_class()

        if not is_installed(name):
            status = "uninstalled"
        elif is_enabled(name):
            status = "enabled"
        else:
            status = "disabled"

        dependencies = plugin.dependencies

        if dependencies:
            dependency_text = ", ".join(dependencies)
        else:
            dependency_text = "None"

        print(f"Name:         {plugin.name}")
        print(f"Version:      {plugin.version}")
        print(f"Description:  {plugin.description}")
        print(f"Status:       {status}")
        print(f"Dependencies: {dependency_text}")