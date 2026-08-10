from riya.tools.definition import Tool


class ToolRegistry:
    """
    Registry containing all available RIYA tools.
    """

    def __init__(self):
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool):
        if not isinstance(tool, Tool):
            raise TypeError(
                "Expected a Tool instance."
            )

        if tool.name in self._tools:
            raise ValueError(
                f"Tool '{tool.name}' is already registered."
            )

        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def exists(self, name: str) -> bool:
        return name in self._tools

    def list(self) -> list[Tool]:
        return list(self._tools.values())

    def remove(self, name: str) -> bool:
        if name not in self._tools:
            return False

        del self._tools[name]
        return True