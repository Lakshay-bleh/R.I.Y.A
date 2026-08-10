from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum


class MemoryType(Enum):
    """The kind of thing a memory record holds."""

    FACT = "fact"
    PREFERENCE = "preference"
    CONVERSATION = "conversation"
    TASK = "task"
    WORKSPACE = "workspace"
    SYSTEM = "system"

    @classmethod
    def coerce(cls, value):
        """Return a MemoryType from a member or its string value."""

        if isinstance(value, cls):
            return value

        if isinstance(value, str):
            try:
                return cls(value.strip().lower())

            except ValueError:
                pass

        raise ValueError(
            f"Unknown memory type: {value!r}"
        )


def utc_now():
    """Return the current UTC time as an ISO 8601 string."""

    return datetime.now(timezone.utc).isoformat()


@dataclass
class Memory:
    """A single thing RIYA remembers."""

    id: str
    value: str
    type: MemoryType = MemoryType.FACT
    created_at: str = ""
    updated_at: str = ""
    metadata: dict = field(default_factory=dict)

    def to_dict(self):
        """Return a JSON serialisable version of this memory."""

        return {
            "id": self.id,
            "value": self.value,
            "type": self.type.value,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data):
        """Rebuild a memory from its stored representation."""

        if not isinstance(data, dict):
            raise ValueError(
                "Memory records must be dictionaries."
            )

        memory_id = data.get("id")

        if not isinstance(memory_id, str) or not memory_id:
            raise ValueError(
                "Memory records must have an id."
            )

        value = data.get("value", "")

        if not isinstance(value, str):
            raise ValueError(
                "Memory values must be strings."
            )

        created_at = data.get("created_at") or utc_now()
        metadata = data.get("metadata")

        return cls(
            id=memory_id,
            value=value,
            type=MemoryType.coerce(
                data.get("type", MemoryType.FACT)
            ),
            created_at=created_at,
            updated_at=data.get("updated_at") or created_at,
            metadata=metadata if isinstance(metadata, dict) else {},
        )
