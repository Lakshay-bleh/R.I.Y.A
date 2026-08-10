from riya.tools.registry import ToolRegistry
from riya.tools.result import ToolResult


class ToolExecutor:

    def __init__(
        self,
        registry: ToolRegistry,
    ):
        self.registry = registry

    def execute(
        self,
        name: str,
        *args,
        **kwargs,
    ) -> ToolResult:

        tool = self.registry.get(name)

        if tool is None:
            return ToolResult.failure(
                f"Tool '{name}' not found."
            )

        if not tool.enabled:
            return ToolResult.failure(
                f"Tool '{name}' is disabled."
            )

        try:

            result = tool.execute(
                *args,
                **kwargs,
            )

            return ToolResult.ok(
                result
            )

        except Exception as error:

            return ToolResult.failure(
                str(error)
            )