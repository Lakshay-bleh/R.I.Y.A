from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class ToolCall:
    name: str
    arguments: dict[str, Any] = field(
        default_factory=dict
    )


class FakeToolExecutor:
    """
    Lightweight executor for testing tool integrations.

    It records calls and allows individual tool
    handlers to be registered without executing
    real system operations.
    """

    def __init__(self):
        self.handlers: dict[
            str,
            Callable[..., Any],
        ] = {}

        self.calls: list[ToolCall] = []

    def register(
        self,
        name: str,
        handler: Callable[..., Any],
    ):
        if not isinstance(name, str):
            raise TypeError(
                "Tool name must be a string."
            )

        name = name.strip()

        if not name:
            raise ValueError(
                "Tool name cannot be empty."
            )

        if not callable(handler):
            raise TypeError(
                "Tool handler must be callable."
            )

        self.handlers[name] = handler

        return self

    def execute(
        self,
        name: str,
        **arguments,
    ):
        if not isinstance(name, str):
            raise TypeError(
                "Tool name must be a string."
            )

        name = name.strip()

        if not name:
            raise ValueError(
                "Tool name cannot be empty."
            )

        self.calls.append(
            ToolCall(
                name=name,
                arguments=dict(arguments),
            )
        )

        if name not in self.handlers:
            raise KeyError(
                f"Fake tool '{name}' is not registered."
            )

        return self.handlers[name](
            **arguments
        )

    def called(
        self,
        name: str,
    ) -> bool:
        return any(
            call.name == name
            for call in self.calls
        )

    def call_count(
        self,
        name: str | None = None,
    ) -> int:
        if name is None:
            return len(self.calls)

        return sum(
            call.name == name
            for call in self.calls
        )

    def last_call(self):
        if not self.calls:
            return None

        return self.calls[-1]

    def reset(self):
        self.calls.clear()
        return self


@dataclass
class FakeToolResult:
    success: bool = True
    value: Any = None
    error: str | None = None

    def __bool__(self):
        return self.success


def successful_result(
    value: Any = None,
) -> FakeToolResult:
    return FakeToolResult(
        success=True,
        value=value,
    )


def failed_result(
    error: str,
) -> FakeToolResult:
    return FakeToolResult(
        success=False,
        error=error,
    )


def assert_tool_called(
    executor: FakeToolExecutor,
    name: str,
):
    assert executor.called(name), (
        f"Expected tool '{name}' to be called."
    )


def assert_tool_not_called(
    executor: FakeToolExecutor,
    name: str,
):
    assert not executor.called(name), (
        f"Expected tool '{name}' not to be called."
    )