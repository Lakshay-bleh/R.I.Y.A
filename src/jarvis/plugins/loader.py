import importlib
import traceback

from jarvis.plugins.api import Plugin, PluginContext, validate_plugin
from jarvis.core.registry import commands
from jarvis.plugins.discovery import discover_plugins
from jarvis.plugins.registry import (
    is_enabled,
    is_installed,
)


class PluginLoader:

    def __init__(self):

        # Currently loaded plugins
        self.plugins = {}

        # Every plugin discovered in JARVIS
        self.available_plugins = {}

        self.context = PluginContext(
            commands,
            self.plugins,
            self.available_plugins,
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

        self.plugins.pop(name)
        
    def discover_and_load(self, package_name: str):

        plugin_classes = discover_plugins(package_name)

        loaded = []

        for plugin_class in plugin_classes:

            try:
                plugin = plugin_class()
                
                errors = validate_plugin(plugin)

                if errors:
                    raise ValueError(
                        f"Plugin validation failed: {', '.join(errors)}"
                    )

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

                self.context.available_plugins[plugin.name] = plugin_class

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