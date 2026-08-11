from dataclasses import dataclass, field
from typing import Any, Callable


Hook = Callable[..., Any]


@dataclass
class ToolHooks:
    before: list[Hook] = field(default_factory=list)
    after: list[Hook] = field(default_factory=list)
    error: list[Hook] = field(default_factory=list)

    def add_before(self, hook: Hook):
        self._validate(hook)
        self.before.append(hook)
        return self

    def add_after(self, hook: Hook):
        self._validate(hook)
        self.after.append(hook)
        return self

    def add_error(self, hook: Hook):
        self._validate(hook)
        self.error.append(hook)
        return self

    @staticmethod
    def _validate(hook: Hook):
        if not callable(hook):
            raise TypeError(
                "Hook must be callable."
            )

    def clear(self):
        self.before.clear()
        self.after.clear()
        self.error.clear()
        return self

    def run_before(
        self,
        tool: str,
        arguments: dict[str, Any],
    ):
        for hook in self.before:
            hook(
                tool,
                arguments,
            )

    def run_after(
        self,
        tool: str,
        arguments: dict[str, Any],
        result: Any,
    ):
        for hook in self.after:
            hook(
                tool,
                arguments,
                result,
            )

    def run_error(
        self,
        tool: str,
        arguments: dict[str, Any],
        error: Exception,
    ):
        for hook in self.error:
            hook(
                tool,
                arguments,
                error,
            )


class ToolHookManager:
    def __init__(self):
        self._hooks: dict[
            str,
            ToolHooks,
        ] = {}

    def register(self, tool: str):
        self._validate_name(tool)

        if tool not in self._hooks:
            self._hooks[tool] = ToolHooks()

        return self._hooks[tool]

    def get(self, tool: str):
        self._validate_name(tool)

        return self._hooks.get(
            tool,
            ToolHooks(),
        )

    def remove(self, tool: str):
        self._validate_name(tool)
        self._hooks.pop(tool, None)
        return self

    def clear(self):
        self._hooks.clear()
        return self

    def has(self, tool: str):
        self._validate_name(tool)
        return tool in self._hooks

    @staticmethod
    def _validate_name(tool: str):
        if not isinstance(tool, str):
            raise TypeError(
                "Tool name must be a string."
            )

        if not tool.strip():
            raise ValueError(
                "Tool name cannot be empty."
            )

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
    ):
        self.get(tool).run_before(
            tool,
            arguments,
        )

    def run_after(
        self,
        tool: str,
        arguments: dict[str, Any],
        result: Any,
    ):
        self.get(tool).run_after(
            tool,
            arguments,
            result,
        )

    def run_error(
        self,
        tool: str,
        arguments: dict[str, Any],
        error: Exception,
    ):
        self.get(tool).run_error(
            tool,
            arguments,
            error,
        )