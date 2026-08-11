from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolOutput:
    value: Any = None
    success: bool = True
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if not self.success and self.error is None:
            self.error = "Tool execution failed."

        if self.success:
            self.error = None

    @classmethod
    def success_result(
        cls,
        value: Any = None,
        metadata: dict[str, Any] | None = None,
    ):
        return cls(
            value=value,
            success=True,
            metadata=metadata or {},
        )

    @classmethod
    def failure(
        cls,
        error: str,
        metadata: dict[str, Any] | None = None,
    ):
        if not isinstance(error, str):
            error = str(error)

        return cls(
            value=None,
            success=False,
            error=error,
            metadata=metadata or {},
        )

    def unwrap(self):
        if not self.success:
            raise RuntimeError(
                self.error or "Tool execution failed."
            )

        return self.value

    def unwrap_or(self, default: Any = None):
        if self.success:
            return self.value

        return default

    def serialize(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "value": self.value,
            "error": self.error,
            "metadata": self.metadata,
        }

    def is_success(self) -> bool:
        return self.success

    def is_failure(self) -> bool:
        return not self.success

    def __bool__(self):
        return self.success