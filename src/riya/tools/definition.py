"""
Tool definitions for RIYA.

Contains the core Tool object used by the Tool API and the
ToolDefinition object used to describe and validate tools.
"""

from dataclasses import dataclass, field
from typing import Any, Callable

from riya.tools.metadata import ToolMetadata


@dataclass
class Tool:
    """
    Core RIYA tool.

    This is the object used by the existing Tool API.
    """

    name: str
    description: str
    handler: Callable[..., Any]

    input_schema: dict[str, Any] = field(
        default_factory=dict
    )

    output_schema: dict[str, Any] = field(
        default_factory=dict
    )

    metadata: Any = field(
        default_factory=ToolMetadata
    )

    enabled: bool = True

    def __post_init__(self):
        self.validate()

    def validate(self) -> bool:
        """Validate the tool definition."""

        if not isinstance(self.name, str):
            raise TypeError(
                "Tool name must be a string."
            )

        if not self.name.strip():
            raise ValueError(
                "Tool name cannot be empty."
            )

        if not isinstance(self.description, str):
            raise TypeError(
                "Tool description must be a string."
            )

        if not self.description.strip():
            raise ValueError(
                "Tool description cannot be empty."
            )

        if not callable(self.handler):
            raise TypeError(
                "Tool handler must be callable."
            )

        if not isinstance(self.input_schema, dict):
            raise TypeError(
                "Tool input_schema must be a dictionary."
            )

        if not isinstance(self.output_schema, dict):
            raise TypeError(
                "Tool output_schema must be a dictionary."
            )

        # A plain dictionary is still a fine way to describe a tool;
        # it becomes ToolMetadata so callers get one shape back.
        if isinstance(self.metadata, dict):
            self.metadata = ToolMetadata.from_dict(self.metadata)

        if not isinstance(self.metadata, ToolMetadata):
            raise TypeError(
                "Tool metadata must be a ToolMetadata or a dictionary."
            )

        if not isinstance(self.enabled, bool):
            raise TypeError(
                "Tool enabled state must be a boolean."
            )

        return True

    def execute(
        self,
        *args,
        **kwargs,
    ) -> Any:
        """
        Execute the tool handler.
        """

        if not self.enabled:
            raise RuntimeError(
                f"Tool '{self.name}' is disabled."
            )

        return self.handler(
            *args,
            **kwargs,
        )

    def enable(self) -> None:
        """Enable the tool."""

        self.enabled = True

    def disable(self) -> None:
        """Disable the tool."""

        self.enabled = False

    def is_enabled(self) -> bool:
        """Return whether the tool is enabled."""

        return self.enabled

    def to_dict(self) -> dict[str, Any]:
        """
        Convert tool metadata to a dictionary.

        The callable handler is intentionally not serialized.
        """

        return {
            "name": self.name,
            "description": self.description,
            "input_schema": dict(
                self.input_schema
            ),
            "output_schema": dict(
                self.output_schema
            ),
            "metadata": self.metadata.to_dict(),
            "enabled": self.enabled,
        }

    def inspect(self) -> dict[str, Any]:
        """Return information about the tool."""

        return self.to_dict()

    def __repr__(self) -> str:
        return (
            f"Tool("
            f"name={self.name!r}, "
            f"description={self.description!r}, "
            f"enabled={self.enabled!r})"
        )


@dataclass
class ToolDefinition:
    """
    Tool definition used by v0.8.2.

    This provides a definition-oriented interface while keeping
    compatibility with the existing Tool API.
    """

    name: str
    description: str
    handler: Callable[..., Any]

    input_schema: dict[str, Any] = field(
        default_factory=dict
    )

    output_schema: dict[str, Any] = field(
        default_factory=dict
    )

    metadata: Any = field(
        default_factory=ToolMetadata
    )

    def __post_init__(self):
        self.validate()

    def validate(self) -> bool:
        """Validate the definition."""

        if not isinstance(self.name, str):
            raise TypeError(
                "Tool name must be a string."
            )

        if not self.name.strip():
            raise ValueError(
                "Tool name cannot be empty."
            )

        if not isinstance(self.description, str):
            raise TypeError(
                "Tool description must be a string."
            )

        if not self.description.strip():
            raise ValueError(
                "Tool description cannot be empty."
            )

        if not callable(self.handler):
            raise TypeError(
                "Tool handler must be callable."
            )

        if not isinstance(self.input_schema, dict):
            raise TypeError(
                "Tool input_schema must be a dictionary."
            )

        if not isinstance(self.output_schema, dict):
            raise TypeError(
                "Tool output_schema must be a dictionary."
            )

        # A plain dictionary is still a fine way to describe a tool;
        # it becomes ToolMetadata so callers get one shape back.
        if isinstance(self.metadata, dict):
            self.metadata = ToolMetadata.from_dict(self.metadata)

        if not isinstance(self.metadata, ToolMetadata):
            raise TypeError(
                "Tool metadata must be a ToolMetadata or a dictionary."
            )

        return True

    def to_dict(self) -> dict[str, Any]:
        """Return the serializable definition."""

        return {
            "name": self.name,
            "description": self.description,
            "input_schema": dict(
                self.input_schema
            ),
            "output_schema": dict(
                self.output_schema
            ),
            "metadata": self.metadata.to_dict(),
        }

    def to_tool(self) -> Tool:
        """Convert this definition into a Tool."""

        return Tool(
            name=self.name,
            description=self.description,
            handler=self.handler,
            input_schema=dict(
                self.input_schema
            ),
            output_schema=dict(
                self.output_schema
            ),
            metadata=self.metadata,
        )

    def __repr__(self) -> str:
        return (
            f"ToolDefinition("
            f"name={self.name!r}, "
            f"description={self.description!r})"
        )