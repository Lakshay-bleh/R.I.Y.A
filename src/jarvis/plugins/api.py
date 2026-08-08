from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable


@dataclass
class Command:
    name: str
    description: str
    usage: str
    handler: Callable


class PluginContext:

    def __init__(
        self,
        commands,
        plugins=None,
        available_plugins=None,
        loader=None,
    ):
        self.commands = commands

        self.plugins = (
            plugins
            if plugins is not None
            else {}
        )

        self.available_plugins = (
            available_plugins
            if available_plugins is not None
            else {}
        )

        self.loader = loader

    def register_command(self, command: Command):

        if command.name in self.commands:
            raise ValueError(
                f"Command '{command.name}' is already registered."
            )

        self.commands[command.name] = command.handler

    def unregister_command(self, name: str):

        self.commands.pop(name, None)


class Plugin(ABC):

    @property
    @abstractmethod
    def name(self) -> str:
        pass

    @property
    @abstractmethod
    def version(self) -> str:
        pass

    @property
    def dependencies(self) -> list[str]:
        return []

    @property
    @abstractmethod
    def description(self) -> str:
        pass

    @abstractmethod
    def setup(self, context: PluginContext):
        pass

    def shutdown(self):
        pass

def validate_plugin(plugin):
    errors = []

    if not isinstance(plugin.name, str) or not plugin.name:
        errors.append("Plugin name must be a non-empty string.")

    if not isinstance(plugin.version, str) or not plugin.version:
        errors.append("Plugin version must be a non-empty string.")

    if not isinstance(plugin.description, str):
        errors.append("Plugin description must be a string.")

    if not isinstance(plugin.dependencies, list):
        errors.append("Plugin dependencies must be a list.")

    for dependency in plugin.dependencies:
        if not isinstance(dependency, str) or not dependency:
            errors.append(
                "Plugin dependencies must contain "
                "non-empty strings."
            )

    if not callable(plugin.setup):
        errors.append("Plugin must implement setup().")

    if not callable(plugin.shutdown):
        errors.append("Plugin must implement shutdown().")

    return errors