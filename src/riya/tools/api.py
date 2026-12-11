# Annotations are deferred because this class defines a method
# named list(), which shadows the builtin inside the class body
# and would break every later list[...] annotation.
from __future__ import annotations

from typing import Any

from riya.tools.definition import Tool
from riya.tools.executor import ToolExecutor
from riya.tools.lifecycle import Lifecycle, ToolEvent, ToolState
from riya.tools.registry import ToolRegistry
from riya.tools.result import ToolResult


class ToolAPI:
    """
    Public API for interacting with RIYA tools.

    This class provides a single interface for:
    - registering tools
    - discovering tools
    - inspecting tools
    - removing tools
    - enabling/disabling tools
    - executing tools
    """

    def __init__(
        self,
        registry: ToolRegistry | None = None,
        safety=None,
        timeout=None,
        max_calls=None,
    ):
        self.registry = (
            registry
            if registry is not None
            else ToolRegistry()
        )

        self.safety = safety

        self.executor = ToolExecutor(
            self.registry,
            safety=safety,
            timeout=timeout,
            max_calls=max_calls,
        )

        self.lifecycle = Lifecycle()

        # A registry handed in may already hold tools; start tracking
        # them rather than pretending they do not exist.
        for tool in self.registry.list():
            self.lifecycle.set_state(
                tool.name,
                ToolState.ENABLED if tool.enabled else ToolState.DISABLED,
                force=True,
            )

    # ========================================================
    # REGISTER
    # ========================================================

    def register(
        self,
        tool: Tool,
        replace: bool = False,
    ) -> Tool:

        registered = self.registry.register(tool, replace=replace)

        self.lifecycle.set_state(
            registered.name,
            ToolState.ENABLED if registered.enabled else ToolState.DISABLED,
            force=True,
        )

        self.lifecycle.emit(ToolEvent.REGISTERED, registered.name)

        return registered

    def register_all(
        self,
        tools,
        replace: bool = False,
    ) -> list:

        registered = self.registry.register_all(tools, replace=replace)

        for tool in registered:
            self.lifecycle.set_state(
                tool.name,
                ToolState.ENABLED if tool.enabled else ToolState.DISABLED,
                force=True,
            )

            self.lifecycle.emit(ToolEvent.REGISTERED, tool.name)

        return registered

    # ========================================================
    # CREATE + REGISTER
    # ========================================================

    def create(
        self,
        name: str,
        description: str,
        handler,
        metadata: dict[str, Any] | None = None,
        replace: bool = False,
    ) -> Tool:

        tool = Tool(
            name=name,
            description=description,
            handler=handler,
            metadata=metadata or {},
        )

        self.register(tool, replace=replace)

        return tool

    # ========================================================
    # GET
    # ========================================================

    def get(
        self,
        name: str,
    ) -> Tool | None:

        return self.registry.get(name)

    # ========================================================
    # EXISTS
    # ========================================================

    def exists(
        self,
        name: str,
    ) -> bool:

        return self.registry.exists(name)

    # ========================================================
    # LIST
    # ========================================================

    def list(self, enabled_only: bool = False) -> list[Tool]:

        return self.registry.list(enabled_only=enabled_only)

    def names(self) -> list[str]:

        return self.registry.names()

    def count(self) -> int:

        return self.registry.count()

    # ========================================================
    # DISCOVERY
    # ========================================================

    def find(
        self,
        category=None,
        tag=None,
        capability=None,
        enabled_only: bool = False,
    ) -> list[Tool]:

        return self.registry.find(
            category=category,
            tag=tag,
            capability=capability,
            enabled_only=enabled_only,
        )

    def search(self, query: str) -> list[Tool]:

        return self.registry.search(query)

    def categories(self) -> list[str]:

        return self.registry.categories()

    def tags(self) -> list[str]:

        return self.registry.tags()

    def capabilities(self) -> list[str]:

        return self.registry.capabilities()

    # ========================================================
    # LOOKUP
    # ========================================================

    def require(self, name: str) -> Tool:

        return self.registry.require(name)

    def inspect(self, name: str):

        tool = self.get(name)

        return None if tool is None else tool.inspect()

    # ========================================================
    # REMOVE
    # ========================================================

    def remove(
        self,
        name: str,
    ) -> bool:

        if not self.registry.remove(name):
            return False

        self.lifecycle.set_state(name, ToolState.REMOVED, force=True)

        self.lifecycle.emit(ToolEvent.REMOVED, name)

        return True

    def clear(self) -> int:

        names = self.registry.names()

        removed = self.registry.clear()

        for name in names:
            self.lifecycle.set_state(name, ToolState.REMOVED, force=True)

            self.lifecycle.emit(ToolEvent.REMOVED, name)

        return removed

    # ========================================================
    # LIFECYCLE
    # ========================================================

    def state(self, name: str):

        return self.lifecycle.state(name)

    def on(self, event, listener):

        return self.lifecycle.on(event, listener)

    def off(self, event, listener) -> bool:

        return self.lifecycle.off(event, listener)

    def history(self, event=None, name=None) -> list:

        return self.lifecycle.history(event=event, name=name)

    # ========================================================
    # ENABLE
    # ========================================================

    def enable(
        self,
        name: str,
    ) -> bool:

        tool = self.get(name)

        if tool is None:
            return False

        tool.enable()

        self.lifecycle.set_state(name, ToolState.ENABLED, force=True)

        self.lifecycle.emit(ToolEvent.ENABLED, name)

        return True

    # ========================================================
    # DISABLE
    # ========================================================

    def disable(
        self,
        name: str,
    ) -> bool:

        tool = self.get(name)

        if tool is None:
            return False

        tool.disable()

        self.lifecycle.set_state(name, ToolState.DISABLED, force=True)

        self.lifecycle.emit(ToolEvent.DISABLED, name)

        return True

    # ========================================================
    # EXECUTE
    # ========================================================

    def execute(
        self,
        name: str,
        /,
        *args,
        **kwargs,
    ) -> ToolResult:

        result = self.executor.execute(
            name,
            *args,
            **kwargs,
        )

        self.lifecycle.emit(
            ToolEvent.EXECUTED if result.success else ToolEvent.FAILED,
            name,
            success=result.success,
            error=result.error,
        )

        return result

    def execute_all(self, calls) -> list[ToolResult]:

        return self.executor.execute_all(calls)