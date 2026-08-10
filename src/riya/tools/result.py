from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolResult:
    """
    Standard result returned by a RIYA tool.

    Every execution produces one of these, successful or not, so
    callers never have to guess whether an exception escaped. The
    error is always a string, and value is only meaningful when
    success is True.
    """

    success: bool

    value: Any = None

    error: str | None = None

    metadata: dict[str, Any] | None = None

    # Filled in by the executor so a result can be traced back to
    # the tool that produced it and how long it took.
    tool: str | None = None

    duration: float | None = None

    @classmethod
    def ok(
        cls,
        value=None,
        metadata=None,
        tool=None,
        duration=None,
    ):
        return cls(
            success=True,
            value=value,
            metadata=metadata,
            tool=tool,
            duration=duration,
        )

    @classmethod
    def failure(
        cls,
        error: str,
        metadata=None,
        tool=None,
        duration=None,
    ):
        return cls(
            success=False,
            error=str(error),
            metadata=metadata,
            tool=tool,
            duration=duration,
        )

    def __bool__(self) -> bool:
        """A result is truthy when the tool succeeded."""

        return self.success

    def unwrap(self) -> Any:
        """Return the value, or raise if the tool failed.

        For callers that would rather not check success by hand.
        """

        if not self.success:
            raise ToolExecutionError(
                self.error or "Tool execution failed."
            )

        return self.value

    def unwrap_or(self, default: Any) -> Any:
        """Return the value, or default if the tool failed."""

        return self.value if self.success else default

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable view of this result."""

        return {
            "success": self.success,
            "value": self.value,
            "error": self.error,
            "metadata": dict(self.metadata or {}),
            "tool": self.tool,
            "duration": self.duration,
        }

    def __repr__(self) -> str:
        if self.success:
            return (
                f"ToolResult(success=True, "
                f"tool={self.tool!r}, "
                f"value={self.value!r})"
            )

        return (
            f"ToolResult(success=False, "
            f"tool={self.tool!r}, "
            f"error={self.error!r})"
        )


class ToolExecutionError(RuntimeError):
    """Raised by ToolResult.unwrap() when the tool failed."""
