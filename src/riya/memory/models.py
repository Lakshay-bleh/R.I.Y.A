# Defines what a memory is 
# Minimum : key, val, createdAt, updatedAt

from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class MemoryType(str, Enum):
    USER_PREFERENCE = "user_preference"
    FACT = "fact"
    CONVERSATION = "conversation"
    TASK = "task"
    WORKSPACE = "workspace"
    SYSTEM = "system"

    # Alias: MemoryType.PREFERENCE is MemoryType.USER_PREFERENCE.
    # Aliases do not show up when iterating MemoryType.
    PREFERENCE = "user_preference"

    @classmethod
    def coerce(cls, value) -> "MemoryType":
        """Return a MemoryType from a member or its string value."""

        if isinstance(value, cls):
            return value

        if isinstance(value, str):
            wanted = value.strip().lower()

            wanted = _TYPE_ALIASES.get(wanted, wanted)

            try:
                return cls(wanted)

            except ValueError:
                pass

        raise ValueError(
            f"Unknown memory type: {value!r}"
        )


# Spellings callers reasonably reach for, mapped to real values.
_TYPE_ALIASES = {
    "preference": "user_preference",
    "preferences": "user_preference",
    "user_preferences": "user_preference",
    "conversations": "conversation",
    "facts": "fact",
    "tasks": "task",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Memory:
    id: str
    type: MemoryType
    value: Any
    created_at: str
    updated_at: str

    def to_dict(self) -> dict:
        data = asdict(self)
        data["type"] = self.type.value
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Memory":
        return cls(
            id=str(data["id"]),
            type=MemoryType.coerce(data["type"]),
            value=data.get("value"),
            created_at=str(data["created_at"]),
            updated_at=str(data["updated_at"]),
        )