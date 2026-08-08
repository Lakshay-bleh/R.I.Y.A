import importlib
import traceback

from jarvis.plugins.api import (
    Plugin,
    PluginContext,
    validate_plugin,
)

from jarvis.core.registry import commands
from jarvis.plugins.discovery import discover_plugins

from jarvis.plugins.dependencies import (
    check_dependencies,
)

from jarvis.plugins.registry import (
    is_enabled,
    is_installed,
    get_installed_version,
    set_enabled,
    install,
    set_installed_version,
    uninstall,
    update_version,
)


class PluginLoader:

    def __init__(self):

        # Currently loaded plugins
        self.plugins = {}

        # Every discovered plugin
        self.context = PluginContext(
            commands,
            self.plugins,
            {},
            self,
        )

    # =====================================================
    # Load
    # =====================================================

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
                    f"Plugin validation failed: "
                    f"{'; '.join(errors)}"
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

    # =====================================================
    # Unload
    # =====================================================

    def unload(self, name: str):

        plugin = self.plugins.get(name)

        if plugin is None:
            return

        plugin.shutdown()

        commands_to_remove = []

        for command_name, handler in self.context.commands.items():

            if getattr(handler, "__self__", None) is plugin:
                commands_to_remove.append(command_name)

        for command_name in commands_to_remove:
            self.context.unregister_command(command_name)

        self.plugins.pop(name, None)

    # =====================================================
    # Discover + Load
    # =====================================================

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

                self.context.available_plugins[
                    plugin.name
                ] = plugin_class

                if plugin.name in self.plugins:
                    continue

                if not is_installed(plugin.name):
                    continue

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

    # =====================================================
    # Enable
    # =====================================================

    def enable(self, name: str):

        plugin_class = (
            self.context.available_plugins.get(name)
        )

        if plugin_class is None:
            return False, (
                f"Plugin '{name}' not found."
            )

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

            plugin = plugin_class()

            errors = validate_plugin(plugin)

            if errors:
                return False, (
                    f"Plugin validation failed: "
                    f"{'; '.join(errors)}"
                )

        try:

            plugin.setup(self.context)

            self.plugins[name] = plugin

            set_enabled(name, True)

            return True, (
                f"Plugin '{name}' enabled."
            )

        except Exception as e:

            return False, (
                f"Plugin '{name}' failed to enable: {e}"
            )

    # =====================================================
    # Disable
    # =====================================================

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

            set_enabled(name, False)

            self.plugins.pop(name, None)

            return True, (
                f"Plugin '{name}' disabled."
            )

        except Exception as e:

            return False, (
                f"Plugin '{name}' failed to disable: {e}"
            )

    # =====================================================
    # Install
    # =====================================================

    def _install(
        self,
        name: str,
        installing: set[str],
    ):

        plugin_class = (
            self.context.available_plugins.get(name)
        )

        if plugin_class is None:
            return False, (
                f"Plugin '{name}' not found."
            )

        if is_installed(name):
            return False, (
                f"Plugin '{name}' is already installed."
            )

        if name in installing:
            return False, (
                f"Circular dependency detected "
                f"involving '{name}'."
            )

        installing.add(name)

        try:

            plugin = plugin_class()

            errors = validate_plugin(plugin)

            if errors:
                return False, (
                    f"Plugin validation failed: "
                    f"{'; '.join(errors)}"
                )

            # ---------------------------------------------
            # Install dependencies first
            # ---------------------------------------------

            for dependency in plugin.dependencies:

                if is_installed(dependency):
                    continue

                success, message = self._install(
                    dependency,
                    installing,
                )

                if not success:
                    return False, (
                        f"Cannot install '{name}'. "
                        f"Dependency '{dependency}' "
                        f"failed: {message}"
                    )

            # ---------------------------------------------
            # Install plugin
            # ---------------------------------------------

            success, message = install(
                name,
                plugin.version,
            )

            if not success:
                return False, message

            # ---------------------------------------------
            # Enable immediately
            # ---------------------------------------------

            try:

                plugin.setup(self.context)

                self.plugins[name] = plugin

                set_enabled(name, True)

            except Exception as e:

                uninstall(name)

                return False, (
                    f"Plugin '{name}' failed to load: {e}"
                )

            return True, (
                f"Plugin '{name}' installed."
            )

        finally:

            installing.discard(name)

    def install(self, name: str):

        return self._install(
            name,
            set(),
        )

    # =====================================================
    # Update
    # =====================================================
    def update(self, name: str):

        plugin_class = (
            self.context.available_plugins.get(name)
        )

        if plugin_class is None:
            return False, f"Plugin '{name}' not found."

        if not is_installed(name):
            return False, (
                f"Plugin '{name}' is not installed."
            )

        new_plugin = plugin_class()

        errors = validate_plugin(new_plugin)

        if errors:
            return False, (
                f"Plugin validation failed: "
                f"{'; '.join(errors)}"
            )

        new_version = new_plugin.version
        old_version = get_installed_version(name)

        if old_version is None:
            return False, (
                f"Plugin '{name}' has no "
                f"recorded version."
            )

        # ---------------------------------------------
        # Version check
        # ---------------------------------------------

        try:

            from packaging.version import Version

            if Version(new_version) <= Version(old_version):
                return False, (
                    f"Plugin '{name}' is already "
                    f"up to date (v{old_version})."
                )

        except Exception:

            if new_version == old_version:
                return False, (
                    f"Plugin '{name}' is already "
                    f"up to date (v{old_version})."
                )

        # ---------------------------------------------
        # Dependency check
        # ---------------------------------------------

        ok, missing = check_dependencies(new_plugin)

        if not ok:

            for dependency in missing:

                print(
                    f"Installing dependency "
                    f"'{dependency}'..."
                )

                success, message = self.install(
                    dependency
                )

                if not success:
                    return False, (
                        f"Cannot update '{name}'. "
                        f"Dependency '{dependency}' "
                        f"failed: {message}"
                    )

        # ---------------------------------------------
        # Save old plugin
        # ---------------------------------------------

        old_plugin = self.plugins.get(name)

        # ---------------------------------------------
        # Remove old plugin temporarily
        # ---------------------------------------------

        try:

            if old_plugin is not None:

                old_plugin.shutdown()

                commands_to_remove = []

                for command_name, handler in (
                    self.context.commands.items()
                ):

                    if getattr(
                        handler,
                        "__self__",
                        None,
                    ) is old_plugin:

                        commands_to_remove.append(
                            command_name
                        )

                for command_name in commands_to_remove:
                    self.context.unregister_command(
                        command_name
                    )

            # -----------------------------------------
            # Try new plugin
            # -----------------------------------------

            new_plugin.setup(self.context)

            self.plugins[name] = new_plugin

            # -----------------------------------------
            # ONLY NOW update registry
            # -----------------------------------------

            success, message = update_version(
                name,
                new_version,
            )

            if not success:

                # Remove new plugin commands
                commands_to_remove = []

                for command_name, handler in (
                    self.context.commands.items()
                ):

                    if getattr(
                        handler,
                        "__self__",
                        None,
                    ) is new_plugin:

                        commands_to_remove.append(
                            command_name
                        )

                for command_name in commands_to_remove:
                    self.context.unregister_command(
                        command_name
                    )

                raise RuntimeError(message)

            return True, (
                f"Plugin '{name}' updated "
                f"from v{old_version} "
                f"to v{new_version}."
            )

        except Exception as e:

            # -----------------------------------------
            # Remove failed new plugin
            # -----------------------------------------

            commands_to_remove = []

            for command_name, handler in (
                self.context.commands.items()
            ):

                if getattr(
                    handler,
                    "__self__",
                    None,
                ) is new_plugin:

                    commands_to_remove.append(
                        command_name
                    )

            for command_name in commands_to_remove:
                self.context.unregister_command(
                    command_name
                )

            # -----------------------------------------
            # Restore old plugin
            # -----------------------------------------

            if old_plugin is not None:

                try:

                    old_plugin.setup(self.context)

                    self.plugins[name] = old_plugin

                except Exception as rollback_error:

                    self.plugins.pop(name, None)

                    return False, (
                        f"Plugin '{name}' update failed: "
                        f"{e}. "
                        f"Rollback failed: "
                        f"{rollback_error}"
                    )

            else:

                self.plugins.pop(name, None)

            # -----------------------------------------
            # Restore registry version
            # -----------------------------------------

            set_installed_version(
                name,
                old_version,
            )

            return False, (
                f"Plugin '{name}' update failed: {e}. "
                f"Rolled back to v{old_version}."
            )

    # =====================================================
    # Uninstall
    # =====================================================

    def uninstall(self, name: str):

        plugin_class = (
            self.context.available_plugins.get(name)
        )

        if plugin_class is None:
            return False, (
                f"Plugin '{name}' not found."
            )

        if not is_installed(name):
            return False, (
                f"Plugin '{name}' is already uninstalled."
            )

        # ---------------------------------------------
        # Check dependents
        # ---------------------------------------------

        for plugin_name, other_class in (
            self.context.available_plugins.items()
        ):

            if plugin_name == name:
                continue

            if not is_installed(plugin_name):
                continue

            other_plugin = other_class()

            if name in other_plugin.dependencies:

                return False, (
                    f"Cannot uninstall '{name}'. "
                    f"Required by: {plugin_name}"
                )

        # ---------------------------------------------
        # Shutdown loaded plugin
        # ---------------------------------------------

        plugin = self.plugins.get(name)

        if plugin is not None:

            try:
                plugin.shutdown()

            except Exception as e:

                return False, (
                    f"Plugin '{name}' failed to "
                    f"shutdown: {e}"
                )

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

        # ---------------------------------------------
        # Uninstall
        # ---------------------------------------------

        success, message = uninstall(name)

        if not success:
            return False, message

        return True, message