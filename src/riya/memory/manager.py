# Public API for memory operations.
#
# v0.7.2 adds deterministic memory search.
#
# This is what the rest of RIYA talks to.

from typing import Any
from uuid import uuid4

from riya.memory.models import (
    MIN_IMPORTANCE,
    Memory,
    MemoryType,
    normalize_importance,
    normalize_tags,
    utc_now,
)

from riya.memory.store import MemoryStore


ID_PREFIX = "mem_"
ID_LENGTH = 12


class MemoryManager:

    def __init__(self, store=None):
        self.store = (
            store
            if store is not None
            else MemoryStore()
        )

        self._memories = self._load()

    # ========================================================
    # INTERNALS
    # ========================================================

    def _load(self) -> dict:
        """Read every valid memory out of the store."""

        data = self.store.load() or {}

        records = data.get("memories") or {}

        memories = {}

        for record in records.values():

            try:
                memory = Memory.from_dict(record)

            except (KeyError, TypeError, ValueError):
                continue

            memories[memory.id] = memory

        return memories

    def _save(self):
        """Write the current memories back to the store."""

        self.store.save(
            {
                memory_id: memory.to_dict()
                for memory_id, memory in self._memories.items()
            }
        )

    @staticmethod
    def _generate_id() -> str:
        return ID_PREFIX + uuid4().hex[:ID_LENGTH]

    @staticmethod
    def _validate_value(value: Any):
        """Values may be any JSON-serialisable thing, but not blank."""

        if value is None:
            raise ValueError(
                "Memory values cannot be None."
            )

        if isinstance(value, str) and not value.strip():
            raise ValueError(
                "Memory values cannot be empty."
            )

    # ========================================================
    # CREATE
    # ========================================================

    def remember(
        self,
        value: Any,
        memory_type=MemoryType.FACT,
        importance: int = MIN_IMPORTANCE,
        tags=None,
        metadata=None,
    ) -> Memory:
        """Store a new memory and return it."""

        self._validate_value(value)

        timestamp = utc_now()

        memory = Memory(
            id=self._generate_id(),
            type=MemoryType.coerce(memory_type),
            value=value,
            created_at=timestamp,
            updated_at=timestamp,
            importance=normalize_importance(importance),
            tags=normalize_tags(tags),
            metadata=dict(metadata or {}),
        )

        self._memories[memory.id] = memory

        self._save()

        return memory

    # ========================================================
    # READ
    # ========================================================

    def get(self, memory_id: str):
        """Return a memory by id, or None if it is unknown."""

        return self._memories.get(memory_id)

    def exists(self, memory_id: str) -> bool:
        """Return True if a memory with this id is stored."""

        return memory_id in self._memories

    def list(
        self,
        memory_type=None,
        tags=None,
        min_importance=None,
    ) -> list:
        """Return memories, narrowed by type, tags and importance.

        Filters combine: passing tags and a min_importance returns
        only memories that satisfy both. A memory must carry every
        requested tag, not just one of them.
        """

        memories = list(self._memories.values())

        if memory_type is not None:
            wanted = MemoryType.coerce(memory_type)

            memories = [
                memory
                for memory in memories
                if memory.type == wanted
            ]

        wanted_tags = normalize_tags(tags)

        if wanted_tags:
            memories = [
                memory
                for memory in memories
                if all(
                    tag in memory.tags
                    for tag in wanted_tags
                )
            ]

        if min_importance is not None:
            floor = normalize_importance(min_importance)

            memories = [
                memory
                for memory in memories
                if memory.importance >= floor
            ]

        return memories

    def tags(self) -> list:
        """Return every tag currently in use, sorted."""

        seen = set()

        for memory in self._memories.values():
            seen.update(memory.tags)

        return sorted(seen)

    def count(self) -> int:
        """Return how many memories are stored."""

        return len(self._memories)

    # ========================================================
    # SEARCH
    # ========================================================

    def search(
        self,
        query: str,
        memory_type=None,
        tags=None,
        min_importance=None,
    ) -> list:
        """Find memories whose value contains query.

        Matching is case-insensitive and substring based, so it is
        deterministic and needs no index. Non-string values are
        compared by their text form, which lets search("123") find
        a memory stored as the number 12345.

        Usage:
            manager.search("python")
            manager.search(
                "python",
                memory_type=MemoryType.FACT,
            )
        """

        if not isinstance(query, str):
            raise TypeError(
                "Search queries must be strings."
            )

        needle = query.strip().lower()

        if not needle:
            return []

        candidates = self.list(
            memory_type,
            tags=tags,
            min_importance=min_importance,
        )

        return [
            memory
            for memory in candidates
            if needle in str(memory.value).lower()
        ]

    # ========================================================
    # UPDATE
    # ========================================================

    def update(
        self,
        memory_id: str,
        value: Any = None,
        memory_type=None,
        importance=None,
        tags=None,
        metadata=None,
    ):
        """Update a memory in place and return it, or None if missing."""

        memory = self._memories.get(memory_id)

        if memory is None:
            return None

        if value is not None:
            self._validate_value(value)

            memory.value = value

        if memory_type is not None:
            memory.type = MemoryType.coerce(memory_type)

        if importance is not None:
            memory.importance = normalize_importance(importance)

        if tags is not None:
            memory.tags = normalize_tags(tags)

        if metadata is not None:
            memory.metadata = dict(metadata)

        memory.updated_at = utc_now()

        self._save()

        return memory

    def add_tag(self, memory_id: str, tag: str):
        """Add one tag to a memory. Returns the memory, or None."""

        memory = self._memories.get(memory_id)

        if memory is None:
            return None

        wanted = normalize_tags(tag)

        if not wanted:
            raise ValueError(
                "Tags cannot be empty."
            )

        changed = False

        for name in wanted:
            if name not in memory.tags:
                memory.tags.append(name)
                changed = True

        if changed:
            memory.updated_at = utc_now()

            self._save()

        return memory

    def remove_tag(self, memory_id: str, tag: str):
        """Remove one tag from a memory. Returns the memory, or None."""

        memory = self._memories.get(memory_id)

        if memory is None:
            return None

        changed = False

        for name in normalize_tags(tag):
            if name in memory.tags:
                memory.tags.remove(name)
                changed = True

        if changed:
            memory.updated_at = utc_now()

            self._save()

        return memory

    def set_importance(self, memory_id: str, importance: int):
        """Set a memory's importance. Returns the memory, or None."""

        return self.update(
            memory_id,
            importance=normalize_importance(importance),
        )

    # ========================================================
    # DELETE
    # ========================================================

    def delete(self, memory_id: str) -> bool:
        """Delete a memory. Returns True if something was deleted."""

        if memory_id not in self._memories:
            return False

        del self._memories[memory_id]

        self._save()

        return True

    def clear(self) -> bool:
        """Delete every memory."""

        self._memories = {}

        self.store.clear()

        return True
