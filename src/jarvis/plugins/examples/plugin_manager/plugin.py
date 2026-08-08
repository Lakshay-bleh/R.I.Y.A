from jarvis.plugins.api import Plugin, PluginContext, Command

from jarvis.plugins.dependencies import check_dependencies, find_dependents
from jarvis.plugins.registry import (
    is_enabled,
    is_installed,
    set_enabled,
    install,
    uninstall,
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

    def plugin_list(self, args):

        print("Plugins:")
        print()

        for name in sorted(self.context.available_plugins):

            if not is_installed(name):
                status = "uninstalled"
            elif is_enabled(name):
                status = "enabled"
            else:
                status = "disabled"

            print(f"{status:12} {name}")

    def plugin_enable(self, args):

        if not args:
            print("Usage: plugin-enable <name>")
            return

        name = args[0]

        plugin_class = self.context.available_plugins.get(name)

        if plugin_class is None:
            print(f"Plugin '{name}' not found.")
            return

        if is_enabled(name):
            print(f"Plugin '{name}' is already enabled.")
            return

        if not is_installed(name):
            print(
                f"Plugin '{name}' is not installed. "
                f"Use 'plugin-install {name}' first."
            )
            return

        plugin = plugin_class()

        plugin.setup(self.context)

        self.context.plugins[name] = plugin

        set_enabled(name, True)

        print(f"Plugin '{name}' enabled.")


    def plugin_disable(self, args):

        if not args:
            print("Usage: plugin-disable <name>")
            return

        name = args[0]

        plugin = self.context.plugins.get(name)

        if plugin is None:
            print(f"Plugin '{name}' not found.")
            return

        if not is_enabled(name):
            print(f"Plugin '{name}' is already disabled.")
            return

        set_enabled(name, False)

        plugin.shutdown()

        commands_to_remove = []

        for command_name, handler in self.context.commands.items():

            if getattr(handler, "__self__", None) is plugin:
                commands_to_remove.append(command_name)

        for command_name in commands_to_remove:
            self.context.unregister_command(command_name)

        print(f"Plugin '{name}' disabled.")

    def plugin_install(self, args):

        if not args:
            print("Usage: plugin-install <name>")
            return

        name = args[0]

        plugin_class = self.context.available_plugins.get(name)

        if plugin_class is None:
            print(f"Plugin '{name}' not found.")
            return

        if is_installed(name):
            print(f"Plugin '{name}' is already installed.")
            return

        # Create plugin instance to inspect dependencies
        plugin = plugin_class()

        # Check dependencies before installing
        ok, missing = check_dependencies(plugin)

        if not ok:
            print(
                f"Cannot install '{name}'. "
                f"Missing dependencies: {', '.join(missing)}"
            )
            return

        # Install plugin
        success, message = install(name)

        if not success:
            print(message)
            return

        # Load plugin immediately
        plugin.setup(self.context)

        self.context.plugins[name] = plugin

        print(message)


    def plugin_uninstall(self, args):

        if not args:
            print("Usage: plugin-uninstall <name>")
            return

        name = args[0]

        if name not in self.context.available_plugins:
            print(f"Plugin '{name}' not found.")
            return

        if not is_installed(name):
            print(f"Plugin '{name}' is already uninstalled.")
            return

        dependents = find_dependents(
            name,
            self.context.available_plugins,
        )

        if dependents:
            print(
                f"Cannot uninstall '{name}'. "
                f"Required by: {', '.join(dependents)}"
            )
            return

        success, message = uninstall(name)

        if not success:
            print(message)
            return

        plugin = self.context.plugins.get(name)

        if plugin is not None:
            plugin.shutdown()

            commands_to_remove = []

            for command_name, handler in self.context.commands.items():
                if getattr(handler, "__self__", None) is plugin:
                    commands_to_remove.append(command_name)

            for command_name in commands_to_remove:
                self.context.unregister_command(command_name)

            self.context.plugins.pop(name, None)

        print(message)