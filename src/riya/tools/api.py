# Annotations are deferred because this class defines a method
# named list(), which shadows the builtin inside the class body
# and would break every later list[...] annotation.
from __future__ import annotations

from typing import Any

from riya.tools.definition import Tool
from riya.tools.executor import ToolExecutor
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
    ):
        self.registry = (
            registry
            if registry is not None
            else ToolRegistry()
        )

        self.executor = ToolExecutor(
            self.registry
        )

    # ========================================================
    # REGISTER
    # ========================================================

    def register(
        self,
        tool: Tool,
        replace: bool = False,
    ) -> Tool:

        return self.registry.register(tool, replace=replace)

    def register_all(
        self,
        tools,
        replace: bool = False,
    ) -> list:

        return self.registry.register_all(tools, replace=replace)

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

        return self.registry.remove(name)

    def clear(self) -> int:

        return self.registry.clear()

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

        tool.enabled = True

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

        tool.enabled = False

        return True

    # ========================================================
    # EXECUTE
    # ========================================================

    def execute(
        self,
        name: str,
        *args,
        **kwargs,
    ) -> ToolResult:

        return self.executor.execute(
            name,
            *args,
            **kwargs,
        )

    def execute_all(self, calls) -> list[ToolResult]:

        return self.executor.execute_all(calls)