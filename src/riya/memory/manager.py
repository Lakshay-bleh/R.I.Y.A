# Public API for memory operations.
#
# v0.7.2 adds deterministic memory search.
#
# This is what the rest of RIYA talks to.

from typing import Any
from uuid import uuid4

from riya.memory.models import (
    Memory,
    MemoryType,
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

    def list(self, memory_type=None) -> list:
        """Return every memory, optionally filtered by type."""

        memories = list(self._memories.values())

        if memory_type is None:
            return memories

        wanted = MemoryType.coerce(memory_type)

        return [
            memory
            for memory in memories
            if memory.type == wanted
        ]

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

        return [
            memory
            for memory in self.list(memory_type)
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

        memory.updated_at = utc_now()

        self._save()

        return memory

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
