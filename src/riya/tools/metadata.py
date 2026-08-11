"""
Tool metadata for RIYA.

v0.8.3 introduces a structured metadata object for tools.
"""

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolMetadata:
    """
    Descriptive metadata associated with a RIYA tool.
    """

    version: str = "1.0.0"
    author: str = ""
    category: str = "general"

    tags: list[str] = field(
        default_factory=list
    )

    capabilities: list[str] = field(
        default_factory=list
    )

    input_description: str = ""

    output_description: str = ""

    # How dangerous this tool is. Empty means "work it out from the
    # capabilities and wording"; an explicit value always wins.
    risk: str = ""

    def __post_init__(self):
        self.validate()

    def validate(self) -> bool:
        """Validate metadata."""

        if not isinstance(self.version, str):
            raise TypeError(
                "Tool metadata version must be a string."
            )

        if not self.version.strip():
            raise ValueError(
                "Tool metadata version cannot be empty."
            )

        if not isinstance(self.author, str):
            raise TypeError(
                "Tool metadata author must be a string."
            )

        if not isinstance(self.category, str):
            raise TypeError(
                "Tool metadata category must be a string."
            )

        if not self.category.strip():
            raise ValueError(
                "Tool metadata category cannot be empty."
            )

        if not isinstance(self.tags, list):
            raise TypeError(
                "Tool metadata tags must be a list."
            )

        if not all(
            isinstance(tag, str)
            for tag in self.tags
        ):
            raise TypeError(
                "Tool metadata tags must contain strings."
            )

        if not isinstance(
            self.capabilities,
            list,
        ):
            raise TypeError(
                "Tool metadata capabilities must be a list."
            )

        if not all(
            isinstance(capability, str)
            for capability in self.capabilities
        ):
            raise TypeError(
                "Tool metadata capabilities "
                "must contain strings."
            )

        if not isinstance(
            self.input_description,
            str,
        ):
            raise TypeError(
                "Tool metadata input_description "
                "must be a string."
            )

        if not isinstance(
            self.output_description,
            str,
        ):
            raise TypeError(
                "Tool metadata output_description "
                "must be a string."
            )

        if not isinstance(self.risk, str):
            raise TypeError(
                "Tool metadata risk must be a string."
            )

        if self.risk:
            allowed = {"safe", "low", "moderate", "dangerous"}

            if self.risk.strip().lower() not in allowed:
                raise ValueError(
                    f"Tool metadata risk must be one of "
                    f"{sorted(allowed)}, got {self.risk!r}."
                )

            self.risk = self.risk.strip().lower()

        return True

    def to_dict(self) -> dict[str, Any]:
        """Return a serializable representation."""

        return {
            "version": self.version,
            "author": self.author,
            "category": self.category,
            "tags": list(self.tags),
            "capabilities": list(
                self.capabilities
            ),
            "input_description": (
                self.input_description
            ),
            "output_description": (
                self.output_description
            ),
            "risk": self.risk,
        }

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
    ) -> "ToolMetadata":
        """Create metadata from a dictionary."""

        if not isinstance(data, dict):
            raise TypeError(
                "Tool metadata must be a dictionary."
            )

        return cls(
            version=data.get(
                "version",
                "1.0.0",
            ),
            author=data.get(
                "author",
                "",
            ),
            category=data.get(
                "category",
                "general",
            ),
            tags=list(
                data.get(
                    "tags",
                    [],
                )
            ),
            capabilities=list(
                data.get(
                    "capabilities",
                    [],
                )
            ),
            input_description=data.get(
                "input_description",
                "",
            ),
            output_description=data.get(
                "output_description",
                "",
            ),
            risk=data.get(
                "risk",
                "",
            ),
        )

    # Metadata reads both ways: attribute access for code that knows
    # the shape, and subscript access for code that treats it as the
    # plain dictionary it used to be.

    def __getitem__(self, key: str) -> Any:
        try:
            return getattr(self, key)

        except AttributeError:
            raise KeyError(key)

    def __contains__(self, key) -> bool:
        return isinstance(key, str) and hasattr(self, key)

    def get(self, key: str, default=None) -> Any:
        return getattr(self, key, default)

    def keys(self):
        return self.to_dict().keys()

    def has_tag(self, tag: str) -> bool:
        """Return whether the metadata contains a tag."""

        return tag in self.tags

    def has_capability(
        self,
        capability: str,
    ) -> bool:
        """Return whether the tool has a capability."""

        return capability in self.capabilities

    def add_tag(self, tag: str) -> None:
        """Add a tag if it does not already exist."""

        if not isinstance(tag, str):
            raise TypeError(
                "Tool metadata tag must be a string."
            )

        if not tag.strip():
            raise ValueError(
                "Tool metadata tag cannot be empty."
            )

        if tag not in self.tags:
            self.tags.append(tag)

    def remove_tag(self, tag: str) -> None:
        """Remove a tag if present."""

        if tag in self.tags:
            self.tags.remove(tag)

    def add_capability(
        self,
        capability: str,
    ) -> None:
        """Add a capability if it does not already exist."""

        if not isinstance(
            capability,
            str,
        ):
            raise TypeError(
                "Tool metadata capability "
                "must be a string."
            )

        if not capability.strip():
            raise ValueError(
                "Tool metadata capability "
                "cannot be empty."
            )

        if capability not in self.capabilities:
            self.capabilities.append(
                capability
            )

    def remove_capability(
        self,
        capability: str,
    ) -> None:
        """Remove a capability if present."""

        if capability in self.capabilities:
            self.capabilities.remove(
                capability
            )

    def __repr__(self) -> str:
        return (
            f"ToolMetadata("
            f"version={self.version!r}, "
            f"category={self.category!r}, "
            f"tags={self.tags!r})"
        )