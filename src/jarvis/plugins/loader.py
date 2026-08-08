import importlib

from jarvis.plugins.api import Plugin, PluginContext
from jarvis.core.registry import commands


class PluginLoader:

    def __init__(self):
        self.context = PluginContext(commands)
        self.plugins = {}

    def load(self, module_name: str, class_name: str):
        module = importlib.import_module(module_name)

        plugin_class = getattr(module, class_name)

        plugin = plugin_class()

        if not isinstance(plugin, Plugin):
            raise TypeError("Plugin must inherit from Plugin.")

        plugin.setup(self.context)

        self.plugins[plugin.name] = plugin

        return plugin

    def unload(self, name: str):
        plugin = self.plugins.get(name)

        if plugin is None:
            return

        plugin.shutdown()

        self.plugins.pop(name)