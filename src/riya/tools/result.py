from dataclasses import dataclass
from typing import Any


@dataclass
class ToolResult:
    """
    Standard result returned by a RIYA tool.
    """

    success: bool

    value: Any = None

    error: str | None = None

    metadata: dict[str, Any] | None = None

    @classmethod
    def ok(
        cls,
        value=None,
        metadata=None,
    ):
        return cls(
            success=True,
            value=value,
            metadata=metadata,
        )

    @classmethod
    def failure(
        cls,
        error: str,
        metadata=None,
    ):
        return cls(
            success=False,
            error=error,
            metadata=metadata,
        )