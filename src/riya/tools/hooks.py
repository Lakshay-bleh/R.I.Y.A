from dataclasses import dataclass, field
from typing import Any, Callable


Hook = Callable[..., Any]


@dataclass
class ToolHooks:
    """
    Lifecycle hooks for a single tool.

    before:
        Runs before tool execution.

    after:
        Runs after successful tool execution.

    error:
        Runs when tool execution raises an exception.
    """

    before: list[Hook] = field(default_factory=list)
    after: list[Hook] = field(default_factory=list)
    error: list[Hook] = field(default_factory=list)

    @staticmethod
    def _validate_hook(hook: Hook) -> None:
        if not callable(hook):
            raise TypeError("Hook must be callable.")

    def add_before(self, hook: Hook):
        self._validate_hook(hook)
        self.before.append(hook)
        return self

    def add_after(self, hook: Hook):
        self._validate_hook(hook)
        self.after.append(hook)
        return self

    def add_error(self, hook: Hook):
        self._validate_hook(hook)
        self.error.append(hook)
        return self

    def run_before(
        self,
        tool: str,
        arguments: dict[str, Any],
    ) -> None:
        for hook in self.before:
            hook(tool, arguments)

    def run_after(
        self,
        tool: str,
        arguments: dict[str, Any],
        result: Any,
    ) -> None:
        for hook in self.after:
            hook(tool, arguments, result)

    def run_error(
        self,
        tool: str,
        arguments: dict[str, Any],
        exception: Exception,
    ) -> None:
        for hook in self.error:
            hook(tool, arguments, exception)

    def clear(self):
        self.before.clear()
        self.after.clear()
        self.error.clear()
        return self


class ToolHookManager:
    """
    Manages lifecycle hooks for multiple tools.
    """

    def __init__(self):
        self._hooks: dict[str, ToolHooks] = {}

    @staticmethod
    def _validate_tool_name(tool: str) -> None:
        if not isinstance(tool, str):
            raise TypeError("Tool name must be a string.")

        if not tool.strip():
            raise ValueError("Tool name cannot be empty.")

    def register(self, tool: str) -> ToolHooks:
        self._validate_tool_name(tool)

        if tool not in self._hooks:
            self._hooks[tool] = ToolHooks()

        return self._hooks[tool]

    def get(self, tool: str) -> ToolHooks:
        self._validate_tool_name(tool)

        return self._hooks.get(
            tool,
            ToolHooks(),
        )

    def has(self, tool: str) -> bool:
        self._validate_tool_name(tool)
        return tool in self._hooks

    def remove(self, tool: str):
        self._validate_tool_name(tool)
        self._hooks.pop(tool, None)
        return self

    def clear(self):
        self._hooks.clear()
        return self

    def before(
        self,
        tool: str,
        hook: Hook,
    ):
        self.register(tool).add_before(hook)
        return self

    def after(
        self,
        tool: str,
        hook: Hook,
    ):
        self.register(tool).add_after(hook)
        return self

    def on_error(
        self,
        tool: str,
        hook: Hook,
    ):
        self.register(tool).add_error(hook)
        return self

    def run_before(
        self,
        tool: str,
        arguments: dict[str, Any],
    ) -> None:
        self.get(tool).run_before(
            tool,
            arguments,
        )

    def run_after(
        self,
        tool: str,
        arguments: dict[str, Any],
        result: Any,
    ) -> None:
        self.get(tool).run_after(
            tool,
            arguments,
            result,
        )

    def run_error(
        self,
        tool: str,
        arguments: dict[str, Any],
        exception: Exception,
    ) -> None:
        self.get(tool).run_error(
            tool,
            arguments,
            exception,
        )