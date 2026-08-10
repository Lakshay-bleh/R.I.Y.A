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
    ) -> Tool:

        self.registry.register(tool)

        return tool

    # ========================================================
    # CREATE + REGISTER
    # ========================================================

    def create(
        self,
        name: str,
        description: str,
        handler,
        metadata: dict[str, Any] | None = None,
    ) -> Tool:

        tool = Tool(
            name=name,
            description=description,
            handler=handler,
            metadata=metadata or {},
        )

        self.register(tool)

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

    def list(self) -> list[Tool]:

        return self.registry.list()

    # ========================================================
    # REMOVE
    # ========================================================

    def remove(
        self,
        name: str,
    ) -> bool:

        return self.registry.remove(name)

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