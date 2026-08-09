import importlib
import traceback

from jarvis.plugins.api import (
    Plugin,
    PluginContext,
    validate_plugin,
)

from jarvis.core.registry import commands
from jarvis.plugins.discovery import (
    discover_plugins,
    discover_user_plugins
)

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
    bootstrap_defaults,
)



class PluginLoader:

    def __init__(self, command_registry=None):

        self.plugins = {}

        if command_registry is None:
            command_registry = commands

        self.context = PluginContext(
            command_registry,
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
            return False, f"Plugin '{name}' is not loaded."

        try:
            self._shutdown_plugin(plugin)

            self.plugins.pop(name, None)

            return True, f"Plugin '{name}' unloaded."

        except Exception as e:
            return False, (
                f"Plugin '{name}' failed to unload: {e}"
            )

    # =====================================================
    # Discover + Load
    # =====================================================

    def discover_and_load(self, package_name: str):

        plugin_classes = discover_plugins(package_name)

        # Also discover plugins created by the user.
        plugin_classes.extend(
            discover_user_plugins()
        )

        # On a brand-new install nothing is in the registry yet, so without
        # this no plugin - not even plugin-manager - would register a command.
        bootstrap_defaults()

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

    def discover_user_plugins(self):

        plugins = discover_user_plugins()

        for plugin_class in plugins:

            try:
                plugin = plugin_class()

                self.context.available_plugins[
                    plugin.name
                ] = plugin_class

            except Exception as exc:

                print(
                    f"User plugin discovery failed: "
                    f"{plugin_class}: {exc}"
                )

        return plugins

    def refresh_user_plugins(self):

        plugins = discover_user_plugins()

        discovered = []

        for plugin_class in plugins:

            try:
                plugin = plugin_class()

                name = plugin.name

                self.context.available_plugins[
                    name
                ] = plugin_class

                discovered.append(name)

            except Exception as exc:

                print(
                    f"User plugin refresh failed: "
                    f"{plugin_class}: {exc}"
                )

        return discovered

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

            # Ask the context which commands this plugin owns. The previous
            # version matched handler.__self__, which only works for bound
            # methods - a plugin registering a plain function (every manifest
            # plugin, and the Python template's nested handler) kept its
            # commands after being disabled, and then failed to re-enable with
            # "command is already registered".
            self.context.unregister_plugin_commands(plugin)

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
            return False, (
                f"Plugin '{name}' not found."
            )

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

        # Save the currently registered command names.
        # We cannot rely on handler.__self__ because
        # plugins may register lambdas/functions.
        old_commands = set(
            self.context.commands.keys()
        )

        # ---------------------------------------------
        # Remove old plugin
        # ---------------------------------------------

        try:

            if old_plugin is not None:

                old_plugin.shutdown()

                for command_name in old_commands:
                    self.context.unregister_command(
                        command_name
                    )

            # -----------------------------------------
            # Try new plugin
            # -----------------------------------------

            new_plugin.setup(self.context)

            self.plugins[name] = new_plugin

            # -----------------------------------------
            # Update registry
            # -----------------------------------------

            success, message = update_version(
                name,
                new_version,
            )

            if not success:

                # Remove commands registered by new plugin
                new_commands = set(
                    self.context.commands.keys()
                )

                for command_name in new_commands:
                    self.context.unregister_command(
                        command_name
                    )

                # Restore old plugin
                if old_plugin is not None:

                    old_plugin.setup(
                        self.context
                    )

                    self.plugins[name] = old_plugin

                return False, message

            return True, (
                f"Plugin '{name}' updated "
                f"from v{old_version} "
                f"to v{new_version}."
            )

        except Exception as e:

            # -----------------------------------------
            # Remove whatever commands currently exist
            # -----------------------------------------

            current_commands = set(
                self.context.commands.keys()
            )

            for command_name in current_commands:
                self.context.unregister_command(
                    command_name
                )

            # -----------------------------------------
            # Rollback old plugin
            # -----------------------------------------

            try:

                if old_plugin is not None:

                    old_plugin.setup(
                        self.context
                    )

                    self.plugins[name] = old_plugin

                update_version(
                    name,
                    old_version,
                )

                return False, (
                    f"Plugin '{name}' update failed: "
                    f"{e}. Rolled back to "
                    f"v{old_version}."
                )

            except Exception as rollback_error:

                return False, (
                    f"Plugin '{name}' update failed: "
                    f"{e}. Rollback failed: "
                    f"{rollback_error}"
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

            self.context.unregister_plugin_commands(plugin)

            self.plugins.pop(name, None)

        # ---------------------------------------------
        # Uninstall
        # ---------------------------------------------

        success, message = uninstall(name)

        if not success:
            return False, message

        return True, message

    def _remove_plugin_commands(self, plugin):

        self.context.unregister_plugin_commands(plugin)

    def _shutdown_plugin(self, plugin):

        try:
            plugin.shutdown()
        finally:
            self._remove_plugin_commands(plugin)