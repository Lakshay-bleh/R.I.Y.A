import importlib
import traceback

from jarvis.plugins.api import (
    Plugin,
    PluginContext,
    validate_plugin,
)

from jarvis.core.registry import commands
from jarvis.plugins.discovery import discover_plugins

from jarvis.plugins.registry import (
    is_enabled,
    is_installed,
    get_installed_version,
    set_enabled,
    install,
    uninstall,
    update_version,
)

from jarvis.plugins.dependencies import (
    check_dependencies,
    find_dependents,
)


class PluginLoader:

    def __init__(self):

        # Currently loaded plugins
        self.plugins = {}

        # Every discovered plugin
        self.available_plugins = {}

        self.context = PluginContext(
            commands,
            self.plugins,
            self.available_plugins,
            self,
        )

    def load(self, module_name: str, class_name: str):

        try:
            module = importlib.import_module(module_name)

            plugin_class = getattr(module, class_name)

            plugin = plugin_class()

            if not isinstance(plugin, Plugin):
                raise TypeError(
                    "Plugin must inherit from Plugin."
                )

            errors = validate_plugin(plugin)

            if errors:
                raise ValueError(
                    "Plugin validation failed: "
                    + "; ".join(errors)
                )

            plugin.setup(self.context)

            self.plugins[plugin.name] = plugin

            return plugin

        except Exception as e:

            print(
                f"Plugin load failed: "
                f"{module_name}: {e}"
            )

            traceback.print_exc()

            return None

    def unload(self, name: str):

        plugin = self.plugins.get(name)

        if plugin is None:
            return

        plugin.shutdown()

        self.plugins.pop(name, None)

    def discover_and_load(self, package_name: str):

        plugin_classes = discover_plugins(package_name)

        loaded = []

        for plugin_class in plugin_classes:

            try:

                plugin = plugin_class()

                if not isinstance(plugin, Plugin):
                    continue

                errors = validate_plugin(plugin)

                if errors:

                    print(
                        f"Plugin '{plugin_class.__name__}' "
                        "failed validation:"
                    )

                    for error in errors:
                        print(f"  - {error}")

                    continue

                # Make plugin available to Plugin Manager
                self.context.available_plugins[
                    plugin.name
                ] = plugin_class

                # Already loaded
                if plugin.name in self.plugins:
                    continue

                # Not installed
                if not is_installed(plugin.name):
                    continue

                # Disabled
                if not is_enabled(plugin.name):
                    continue

                plugin.setup(self.context)

                self.plugins[plugin.name] = plugin

                loaded.append(plugin)

            except Exception as e:

                print(
                    f"Plugin load failed: "
                    f"{plugin_class.__name__}: {e}"
                )

                traceback.print_exc()

                continue

        return loaded

    def enable(self, name: str):

        plugin_class = self.context.available_plugins.get(name)

        if plugin_class is None:
            return False, f"Plugin '{name}' not found."

        if not is_installed(name):
            return False, (
                f"Plugin '{name}' is not installed."
            )

        if is_enabled(name):
            return False, (
                f"Plugin '{name}' is already enabled."
            )

        plugin = self.plugins.get(name)

        if plugin is None:

            try:
                plugin = plugin_class()

            except Exception as e:
                return False, (
                    f"Plugin '{name}' failed to create: {e}"
                )

        # Check dependencies before enabling
        ok, missing = check_dependencies(plugin)

        if not ok:
            return False, (
                f"Cannot enable '{name}'. "
                f"Missing dependencies: "
                f"{', '.join(missing)}"
            )

        try:

            errors = validate_plugin(plugin)

            if errors:
                return False, (
                    "Plugin validation failed: "
                    + "; ".join(errors)
                )

            plugin.setup(self.context)

            self.plugins[name] = plugin

            set_enabled(name, True)

            return True, (
                f"Plugin '{name}' enabled."
            )

        except Exception as e:

            set_enabled(name, False)

            return False, (
                f"Plugin '{name}' failed to enable: {e}"
            )

    def disable(self, name: str):

        plugin = self.plugins.get(name)

        if plugin is None:
            return False, (
                f"Plugin '{name}' is not loaded."
            )

        if not is_enabled(name):
            return False, (
                f"Plugin '{name}' is already disabled."
            )

        try:

            plugin.shutdown()

            commands_to_remove = []

            for command_name, handler in (
                self.context.commands.items()
            ):

                if getattr(
                    handler,
                    "__self__",
                    None,
                ) is plugin:

                    commands_to_remove.append(
                        command_name
                    )

            for command_name in commands_to_remove:
                self.context.unregister_command(
                    command_name
                )

            self.plugins.pop(name, None)

            set_enabled(name, False)

            return True, (
                f"Plugin '{name}' disabled."
            )

        except Exception as e:

            return False, (
                f"Plugin '{name}' failed to disable: {e}"
            )
        
    def _install(self, name: str, installing: set[str]):

        if name in installing:
            cycle = " -> ".join(
                list(installing) + [name]
            )

            return False, (
                f"Dependency cycle detected: {cycle}"
            )

        installing.add(name)

        plugin_class = self.context.available_plugins.get(name)

        if plugin_class is None:
            installing.remove(name)
            return False, f"Plugin '{name}' not found."

        if is_installed(name):
            installing.remove(name)
            return True, f"Plugin '{name}' is already installed."

        try:
            plugin = plugin_class()

            errors = validate_plugin(plugin)

            if errors:
                installing.remove(name)
                return False, (
                    "Plugin validation failed: "
                    + "; ".join(errors)
                )

            ok, missing = check_dependencies(plugin)

            if not ok:

                for dependency in missing:

                    print(
                        f"Installing dependency "
                        f"'{dependency}'..."
                    )

                    success, message = self._install(
                        dependency,
                        installing,
                    )

                    if not success:
                        installing.remove(name)
                        return False, (
                            f"Cannot install '{name}'. "
                            f"Dependency '{dependency}' "
                            f"failed: {message}"
                        )

            success, message = install(
                name,
                plugin.version,
            )

            if not success:
                installing.remove(name)
                return False, message

            plugin.setup(self.context)

            self.plugins[name] = plugin

            installing.remove(name)

            return True, message

        except Exception as e:

            if is_installed(name):
                uninstall(name)

            installing.remove(name)

            return False, (
                f"Plugin '{name}' failed to install: {e}"
            )
        
    def install(self, name: str):

        return self._install(
            name,
            set(),
        )
        
    def uninstall(self, name: str):

        if name not in self.context.available_plugins:
            return False, f"Plugin '{name}' not found."

        if not is_installed(name):
            return False, (
                f"Plugin '{name}' is already uninstalled."
            )

        dependents = find_dependents(
            name,
            self.context.available_plugins,
        )

        installed_dependents = [
            dependency
            for dependency in dependents
            if is_installed(dependency)
        ]

        if installed_dependents:
            return False, (
                f"Cannot uninstall '{name}'. "
                f"Required by: "
                f"{', '.join(installed_dependents)}"
            )

        plugin = self.plugins.get(name)

        try:

            if plugin is not None:

                plugin.shutdown()

                commands_to_remove = []

                for command_name, handler in (
                    self.context.commands.items()
                ):
                    if getattr(
                        handler,
                        "__self__",
                        None,
                    ) is plugin:
                        commands_to_remove.append(
                            command_name
                        )

                for command_name in commands_to_remove:
                    self.context.unregister_command(
                        command_name
                    )

                self.plugins.pop(name, None)

            success, message = uninstall(name)

            return success, message

        except Exception as e:

            return False, (
                f"Plugin '{name}' failed to uninstall: {e}"
            )

    def update(self, name: str):

        plugin_class = self.context.available_plugins.get(name)

        if plugin_class is None:
            return False, f"Plugin '{name}' not found."

        if not is_installed(name):
            return False, f"Plugin '{name}' is not installed."

        plugin = plugin_class()

        current_version = plugin.version
        installed_version = get_installed_version(name)

        if installed_version is None:
            return False, (
                f"Plugin '{name}' has no recorded version."
            )

        try:
            from packaging.version import Version

            if Version(current_version) <= Version(installed_version):
                return False, (
                    f"Plugin '{name}' is already up to date "
                    f"(v{installed_version})."
                )

        except Exception:
            if current_version == installed_version:
                return False, (
                    f"Plugin '{name}' is already up to date "
                    f"(v{installed_version})."
                )

        was_enabled = is_enabled(name)

        # Remove currently loaded plugin
        loaded_plugin = self.plugins.get(name)

        if loaded_plugin is not None:

            loaded_plugin.shutdown()

            commands_to_remove = []

            for command_name, handler in self.context.commands.items():

                if getattr(handler, "__self__", None) is loaded_plugin:
                    commands_to_remove.append(command_name)

            for command_name in commands_to_remove:
                self.context.unregister_command(command_name)

            self.plugins.pop(name, None)

        # Update registry version
        success, message = update_version(
            name,
            current_version,
        )

        if not success:
            return False, message

        # Restore plugin
        if was_enabled:

            try:
                plugin.setup(self.context)
                self.plugins[name] = plugin
                set_enabled(name, True)

            except Exception as e:

                set_enabled(name, False)

                return False, (
                    f"Plugin '{name}' updated but failed "
                    f"to reload: {e}"
                )

        return True, (
            f"Plugin '{name}' updated "
            f"from v{installed_version} "
            f"to v{current_version}."
        )