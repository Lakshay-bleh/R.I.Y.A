from jarvis.plugins.api import Plugin, PluginContext, Command

# from jarvis.plugins.dependencies import check_dependencies, find_dependents
from jarvis.plugins.registry import (
    is_enabled,
    is_installed,
    get_installed_version
)
from packaging.version import Version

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
        context.register_command(
            Command(
                name="plugin-update",
                description="Update an installed JARVIS plugin.",
                usage="plugin-update <name>",
                handler=self.plugin_update,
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

            elif not is_enabled(name):
                status = "disabled"

            else:
                status = "enabled"

            installed_version = get_installed_version(name)

            version_info = ""

            if installed_version is None:
                version_info = "version: unknown"

            else:
                try:
                    current = Version(plugin.version)
                    installed = Version(installed_version)

                    if current > installed:
                        version_info = (
                            f"update available: "
                            f"{installed_version} -> {plugin.version}"
                        )
                    else:
                        version_info = (
                            f"v{installed_version}"
                        )

                except Exception:
                    version_info = (
                        f"v{installed_version}"
                    )

            dependencies = plugin.dependencies

            if dependencies:
                dependency_text = ", ".join(dependencies)

                print(
                    f"{status:12} "
                    f"{name:18} "
                    f"{version_info:28} "
                    f"depends on: {dependency_text}"
                )

            else:
                print(
                    f"{status:12} "
                    f"{name:18} "
                    f"{version_info}"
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

        installed_version = get_installed_version(name)

        if installed_version is None:
            installed_version = "unknown"

        dependencies = plugin.dependencies

        if dependencies:
            dependency_text = ", ".join(dependencies)
        else:
            dependency_text = "None"

        print(f"Name:              {plugin.name}")
        print(f"Version:           {plugin.version}")
        print(f"Installed version: {installed_version}")
        print(f"Description:       {plugin.description}")
        print(f"Status:            {status}")
        print(f"Dependencies:      {dependency_text}")

    def plugin_update(self, args):

        if not args:
            print("Usage: plugin-update <name>")
            return

        name = args[0]

        success, message = self.loader.update(name)

        print(message)