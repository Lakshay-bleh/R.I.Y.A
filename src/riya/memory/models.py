# Defines what a memory is 
# Minimum : key, val, createdAt, updatedAt

from dataclasses import dataclass, asdict, field
from datetime import datetime, timedelta, timezone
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


def parse_timestamp(value):
    """Return an aware datetime from an ISO string or datetime."""

    if value is None:
        return None

    if isinstance(value, datetime):
        moment = value

    elif isinstance(value, str):
        try:
            moment = datetime.fromisoformat(value)

        except ValueError:
            raise ValueError(
                f"Invalid timestamp: {value!r}"
            )

    else:
        raise ValueError(
            f"Timestamps must be ISO strings or datetimes, got {value!r}."
        )

    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)

    return moment


def normalize_expiry(expires_at=None, expires_in=None):
    """Return an ISO expiry string from either an instant or a delay.

    expires_at is an absolute moment; expires_in is a number of
    seconds from now. Passing both is a mistake, not a merge.
    """

    if expires_at is not None and expires_in is not None:
        raise ValueError(
            "Pass expires_at or expires_in, not both."
        )

    if expires_in is not None:
        if isinstance(expires_in, bool) or not isinstance(
            expires_in, (int, float)
        ):
            raise ValueError(
                "expires_in must be a number of seconds."
            )

        if expires_in <= 0:
            raise ValueError(
                "expires_in must be greater than zero."
            )

        moment = datetime.now(timezone.utc) + timedelta(
            seconds=expires_in
        )

        return moment.isoformat()

    if expires_at is not None:
        return parse_timestamp(expires_at).isoformat()

    return None


MIN_IMPORTANCE = 0
MAX_IMPORTANCE = 10


def normalize_tags(tags) -> list:
    """Return tags as a lowercased, de-duplicated, ordered list."""

    if tags is None:
        return []

    if isinstance(tags, str):
        tags = [tags]

    try:
        candidates = list(tags)

    except TypeError:
        raise ValueError(
            "Tags must be a string or a sequence of strings."
        )

    cleaned = []

    for tag in candidates:

        if not isinstance(tag, str):
            raise ValueError(
                f"Tags must be strings, got {tag!r}."
            )

        tag = tag.strip().lower()

        if not tag:
            continue

        if tag not in cleaned:
            cleaned.append(tag)

    return cleaned


def normalize_importance(importance) -> int:
    """Return importance as an int inside the allowed range."""

    if isinstance(importance, bool) or not isinstance(importance, int):
        raise ValueError(
            "Importance must be an integer."
        )

    if importance < MIN_IMPORTANCE or importance > MAX_IMPORTANCE:
        raise ValueError(
            f"Importance must be between {MIN_IMPORTANCE} "
            f"and {MAX_IMPORTANCE}."
        )

    return importance


@dataclass
class Memory:
    id: str
    type: MemoryType
    value: Any
    created_at: str
    updated_at: str
    importance: int = MIN_IMPORTANCE
    tags: list = field(default_factory=list)
    metadata: dict = field(default_factory=dict)
    expires_at: str = None

    def is_expired(self, now=None) -> bool:
        """Return True if this memory's expiry has passed."""

        if not self.expires_at:
            return False

        moment = parse_timestamp(now) if now is not None else datetime.now(
            timezone.utc
        )

        return moment >= parse_timestamp(self.expires_at)

    def has_tag(self, tag: str) -> bool:
        """Return True if this memory carries the given tag."""

        if not isinstance(tag, str):
            return False

        return tag.strip().lower() in self.tags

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
            importance=normalize_importance(
                data.get("importance", MIN_IMPORTANCE)
            ),
            tags=normalize_tags(data.get("tags")),
            metadata=dict(data.get("metadata") or {}),
            expires_at=normalize_expiry(
                expires_at=data.get("expires_at")
            ),
        )