from jarvis.plugins.api import Plugin, PluginContext, Command

# from jarvis.plugins.dependencies import check_dependencies, find_dependents

from jarvis.plugins.registry import (
    is_enabled,
    is_installed,
    get_installed_version,
)

from packaging.version import Version

from jarvis.plugins.user_plugin import create_user_plugin, get_plugin_path, remove_user_plugin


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

        # =====================================================
        # Plugin list
        # =====================================================

        context.register_command(
            Command(
                name="plugin-list",
                description="List available JARVIS plugins.",
                usage="plugin-list",
                handler=self.plugin_list,
            )
        )

        # =====================================================
        # Plugin disable
        # =====================================================

        context.register_command(
            Command(
                name="plugin-disable",
                description="Disable a JARVIS plugin.",
                usage="plugin-disable <name>",
                handler=self.plugin_disable,
            )
        )

        # =====================================================
        # Plugin install
        # =====================================================

        context.register_command(
            Command(
                name="plugin-install",
                description="Install a bundled JARVIS plugin.",
                usage="plugin-install <name>",
                handler=self.plugin_install,
            )
        )

        # =====================================================
        # Plugin uninstall
        # =====================================================

        context.register_command(
            Command(
                name="plugin-uninstall",
                description="Uninstall a JARVIS plugin.",
                usage="plugin-uninstall <name>",
                handler=self.plugin_uninstall,
            )
        )

        # =====================================================
        # Plugin enable
        # =====================================================

        context.register_command(
            Command(
                name="plugin-enable",
                description="Enable a JARVIS plugin.",
                usage="plugin-enable <name>",
                handler=self.plugin_enable,
            )
        )

        # =====================================================
        # Plugin info
        # =====================================================

        context.register_command(
            Command(
                name="plugin-info",
                description="Show detailed information about a JARVIS plugin.",
                usage="plugin-info <name>",
                handler=self.plugin_info,
            )
        )

        # =====================================================
        # Plugin update
        # =====================================================

        context.register_command(
            Command(
                name="plugin-update",
                description="Update an installed JARVIS plugin.",
                usage="plugin-update <name>",
                handler=self.plugin_update,
            )
        )

        # =====================================================
        # Plugin create
        # =====================================================

        context.register_command(
            Command(
                name="plugin-create",
                description="Create a new user plugin.",
                usage="plugin-create <name>",
                handler=self.plugin_create,
            )
        )

        # =====================================================
        # No-code plugin building
        # =====================================================

        context.register_command(
            Command(
                name="plugin-new",
                description="Build a plugin interactively. No coding needed.",
                usage="plugin-new [name]",
                handler=self.plugin_new,
            )
        )

        context.register_command(
            Command(
                name="plugin-add-command",
                description="Add another command to a plugin you built.",
                usage="plugin-add-command <plugin>",
                handler=self.plugin_add_command,
            )
        )

        context.register_command(
            Command(
                name="plugin-show",
                description="Show what a plugin you built does.",
                usage="plugin-show <plugin>",
                handler=self.plugin_show,
            )
        )

        context.register_command(
            Command(
                name="plugin-reload",
                description="Reload a JARVIS plugin.",
                usage="plugin-reload <name>",
                handler=self.plugin_reload,
            )
        )

        context.register_command(
            Command(
                name="plugin-remove",
                description="Remove a user-created plugin.",
                usage="plugin-remove <name>",
                handler=self.plugin_remove,
            )
        )

        context.register_command(
            Command(
                name="plugin-path",
                description="Show the path of a user plugin.",
                usage="plugin-path <name>",
                handler=self.plugin_path,
            )
        )

    # =========================================================
    # Plugin list
    # =========================================================

    def plugin_list(self, args):

        print("Plugins:")
        print()

        for name in sorted(
            self.context.available_plugins
        ):

            plugin_class = (
                self.context.available_plugins[name]
            )

            plugin = plugin_class()

            if not is_installed(name):
                status = "uninstalled"

            elif not is_enabled(name):
                status = "disabled"

            else:
                status = "enabled"

            installed_version = (
                get_installed_version(name)
            )

            version_info = ""

            if installed_version is None:

                version_info = "version: unknown"

            else:

                try:

                    current = Version(
                        plugin.version
                    )

                    installed = Version(
                        installed_version
                    )

                    if current > installed:

                        version_info = (
                            f"update available: "
                            f"{installed_version} "
                            f"-> "
                            f"{plugin.version}"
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

                dependency_text = ", ".join(
                    dependencies
                )

                print(
                    f"{status:12} "
                    f"{name:18} "
                    f"{version_info:28} "
                    f"depends on: "
                    f"{dependency_text}"
                )

            else:

                print(
                    f"{status:12} "
                    f"{name:18} "
                    f"{version_info}"
                )

    # =========================================================
    # Plugin enable
    # =========================================================

    def plugin_enable(self, args):

        if not args:

            print(
                "Usage: plugin-enable <name>"
            )

            return

        name = args[0]

        success, message = (
            self.loader.enable(name)
        )

        print(message)

    # =========================================================
    # Plugin disable
    # =========================================================

    def plugin_disable(self, args):

        if not args:

            print(
                "Usage: plugin-disable <name>"
            )

            return

        name = args[0]

        success, message = (
            self.loader.disable(name)
        )

        print(message)

    # =========================================================
    # Plugin install
    # =========================================================

    def plugin_install(self, args):

        if not args:

            print(
                "Usage: plugin-install <name>"
            )

            return

        name = args[0]

        success, message = (
            self.loader.install(name)
        )

        print(message)

    # =========================================================
    # Plugin uninstall
    # =========================================================

    def plugin_uninstall(self, args):

        if not args:

            print(
                "Usage: plugin-uninstall <name>"
            )

            return

        name = args[0]

        success, message = (
            self.loader.uninstall(name)
        )

        print(message)

    # =========================================================
    # Plugin info
    # =========================================================

    def plugin_info(self, args):

        if not args:

            print(
                "Usage: plugin-info <name>"
            )

            return

        name = args[0]

        plugin_class = (
            self.context.available_plugins.get(
                name
            )
        )

        if plugin_class is None:

            print(
                f"Plugin '{name}' not found."
            )

            return

        plugin = plugin_class()

        if not is_installed(name):

            status = "uninstalled"

        elif is_enabled(name):

            status = "enabled"

        else:

            status = "disabled"

        installed_version = (
            get_installed_version(name)
        )

        if installed_version is None:

            installed_version = "unknown"

        dependencies = plugin.dependencies

        if dependencies:

            dependency_text = ", ".join(
                dependencies
            )

        else:

            dependency_text = "None"

        print(
            f"Name:              {plugin.name}"
        )

        print(
            f"Version:           {plugin.version}"
        )

        print(
            f"Installed version: "
            f"{installed_version}"
        )

        print(
            f"Description:       "
            f"{plugin.description}"
        )

        print(
            f"Status:            {status}"
        )

        print(
            f"Dependencies:      "
            f"{dependency_text}"
        )

    # =========================================================
    # Plugin update
    # =========================================================

    def plugin_update(self, args):

        if not args:

            print(
                "Usage: plugin-update <name>"
            )

            return

        name = args[0]

        success, message = (
            self.loader.update(name)
        )

        print(message)

    # =========================================================
    # Plugin create
    # =========================================================
    def plugin_create(self, args):

        if not args:
            print("Usage: plugin-create <name>")
            return

        name = args[0]

        success, message = create_user_plugin(name)

        if not success:
            print(message)
            return

        print(message)

        try:

            from jarvis.plugins.discovery import (
                discover_user_plugins,
            )

            plugin_classes = discover_user_plugins()

            plugin_class = None

            for candidate in plugin_classes:

                try:

                    plugin = candidate()

                    if plugin.name == name:
                        plugin_class = candidate
                        break

                except Exception:
                    continue

            if plugin_class is None:

                print(
                    f"Plugin '{name}' was created "
                    f"but could not be discovered."
                )

                return

            self.context.available_plugins[name] = (
                plugin_class
            )

            success, message = (
                self.loader.install(name)
            )

            print(message)

        except Exception as e:

            print(
                f"Plugin '{name}' created, "
                f"but hot-loading failed: {e}"
            )
            
    # =========================================================
    # No-code plugin building
    # =========================================================

    def _hot_load(self, name):
        """Discover and install a just-written plugin. Returns (ok, message)."""

        from jarvis.plugins.discovery import discover_user_plugins

        plugin_class = None

        for candidate in discover_user_plugins():

            try:
                if candidate().name == name:
                    plugin_class = candidate
                    break

            except Exception:
                continue

        if plugin_class is None:
            return False, (
                f"Plugin '{name}' was saved but could not be loaded."
            )

        self.context.available_plugins[name] = plugin_class

        # install() refuses when the plugin is already installed, which is the
        # normal case when reloading after an edit. Enabling is what actually
        # re-registers the commands.
        if is_installed(name):

            if is_enabled(name):
                self.loader.disable(name)

            return self.loader.enable(name)

        return self.loader.install(name)

    def plugin_new(self, args):

        from jarvis.plugins.wizard import run_wizard

        name = args[0] if args else None

        ok, message, plugin_name = run_wizard(name=name)

        print(message)

        if not ok:
            return

        ok, message = self._hot_load(plugin_name)

        print(message)

        if ok:
            print()
            print(
                f"Ready. Type 'plugin-show {plugin_name}' to see it, "
                f"or just run its commands."
            )

    def plugin_add_command(self, args):

        if not args:
            print("Usage: plugin-add-command <plugin>")
            return

        name = args[0]

        path = get_plugin_path(name)

        if path is None:
            print(f"User plugin '{name}' not found.")
            return

        from jarvis.plugins.wizard import add_command_to_plugin

        ok, message = add_command_to_plugin(path)

        print(message)

        if not ok:
            return

        # Reload so the new command works immediately.
        self.plugin_reload([name])

    def plugin_show(self, args):

        if not args:
            print("Usage: plugin-show <plugin>")
            return

        name = args[0]

        path = get_plugin_path(name)

        if path is None:
            print(f"User plugin '{name}' not found.")
            return

        from jarvis.plugins.manifest import load_manifest
        from jarvis.plugins.wizard import describe_manifest

        data, error = load_manifest(path)

        if error:
            print(error)
            return

        print(describe_manifest(data))

    def plugin_reload(self, args):

        if not args:
            print("Usage: plugin-reload <name>")
            return

        name = args[0]

        if name not in self.context.available_plugins:
            print(f"Plugin '{name}' not found.")
            return

        try:
            # _hot_load re-discovers from disk, then disables and re-enables
            # so the freshly-read definition replaces the running one.
            success, message = self._hot_load(name)

            print(message)

        except Exception as e:

            print(
                f"Plugin reload failed: {e}"
            )

    def plugin_remove(self, args):

        if not args:
            print("Usage: plugin-remove <name>")
            return

        name = args[0]

        # Remove from JARVIS first.
        if name in self.context.available_plugins:

            try:
                if is_enabled(name):

                    success, message = (
                        self.loader.disable(name)
                    )

                    if not success:
                        print(message)
                        return

            except Exception as e:

                print(
                    f"Could not disable plugin: {e}"
                )

                return

        success, message = remove_user_plugin(name)

        if not success:
            print(message)
            return

        self.context.available_plugins.pop(
            name,
            None,
        )

        print(message)

    def plugin_path(self, args):

        if not args:
            print("Usage: plugin-path <name>")
            return

        name = args[0]

        path = get_plugin_path(name)

        if path is None:
            print(
                f"User plugin '{name}' not found."
            )
            return

        print(path)