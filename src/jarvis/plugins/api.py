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