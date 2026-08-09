from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable


@dataclass
class Command:
    name: str
    description: str
    usage: str
    handler: Callable
    plugin: object = None


def _record_command_info(command, owner):
    """Publish a plugin command's metadata for `help`.

    Imported lazily and guarded: a PluginContext built with its own dict (as
    the tests do) must not depend on the global registry being importable.
    """

    try:
        from jarvis.core.registry import command_info

    except Exception:
        return

    plugin_name = getattr(owner, "name", None)

    command_info[command.name] = {
        "description": command.description or "",
        "usage": command.usage or command.name,
        "plugin": plugin_name,
    }


def _forget_command_info(name):

    try:
        from jarvis.core.registry import command_info

    except Exception:
        return

    command_info.pop(name, None)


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

        # Track which plugin owns each command.
        self.command_owners = {}

        # Current workspace.
        self.workspace = None

    # =====================================================
    # Workspace API
    # =====================================================

    def set_workspace(self, workspace):
        self.workspace = workspace

    def get_workspace(self):
        return self.workspace

    def clear_workspace(self):
        self.workspace = None

    # =====================================================
    # Command API
    # =====================================================

    def register_command(
        self,
        command: Command,
        plugin=None,
    ):

        if not isinstance(command, Command):
            raise TypeError(
                "command must be a Command instance."
            )

        if command.name in self.commands:
            raise ValueError(
                f"Command '{command.name}' is already registered."
            )

        if not callable(command.handler):
            raise TypeError(
                f"Handler for command '{command.name}' "
                f"must be callable."
            )

        self.commands[command.name] = command.handler

        owner = plugin

        if owner is None:
            owner = command.plugin

        if owner is None:
            owner = getattr(
                command.handler,
                "__self__",
                None,
            )

        self.command_owners[command.name] = owner

        # Keep the description and usage so `help` can document plugin
        # commands. Without this only the handler survived registration.
        _record_command_info(command, owner)

    def unregister_command(
        self,
        name: str,
    ):

        self.commands.pop(name, None)
        self.command_owners.pop(name, None)

        _forget_command_info(name)

    def unregister_plugin_commands(
        self,
        plugin,
    ):

        commands_to_remove = []

        for command_name, owner in (
            self.command_owners.items()
        ):

            if owner is plugin:
                commands_to_remove.append(
                    command_name
                )

        for command_name in commands_to_remove:
            self.unregister_command(
                command_name
            )

        return commands_to_remove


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
    def setup(
        self,
        context: PluginContext,
    ):
        pass

    def shutdown(self):
        pass


def validate_plugin(plugin):

    errors = []

    if not isinstance(
        plugin.name,
        str,
    ) or not plugin.name:

        errors.append(
            "Plugin name must be a non-empty string."
        )

    if not isinstance(
        plugin.version,
        str,
    ) or not plugin.version:

        errors.append(
            "Plugin version must be a non-empty string."
        )

    if not isinstance(
        plugin.description,
        str,
    ):

        errors.append(
            "Plugin description must be a string."
        )

    if not isinstance(
        plugin.dependencies,
        list,
    ):

        errors.append(
            "Plugin dependencies must be a list."
        )

    else:

        for dependency in plugin.dependencies:

            if (
                not isinstance(
                    dependency,
                    str,
                )
                or not dependency
            ):

                errors.append(
                    "Plugin dependencies must contain "
                    "non-empty strings."
                )

    if not callable(plugin.setup):

        errors.append(
            "Plugin must implement setup()."
        )

    if not callable(plugin.shutdown):

        errors.append(
            "Plugin must implement shutdown()."
        )

    return errors