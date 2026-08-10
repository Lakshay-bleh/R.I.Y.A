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


class MemoryManager:

    def __init__(self, store=None):
        self.store = (
            store
            if store is not None
            else MemoryStore()
        )

    # ========================================================
    # CREATE
    # ========================================================

    def remember(
        self,
        value: Any,
        memory_type=MemoryType.FACT,
    ) -> Memory:

        memory_type = self._normalize_type(
            memory_type
        )

        now = utc_now()

        memory = Memory(
            id=self._generate_id(),
            type=memory_type,
            value=value,
            created_at=now,
            updated_at=now,
        )

        data = self.store.load()

        data["memories"][memory.id] = (
            memory.to_dict()
        )

        self.store.save(
            data["memories"]
        )

        return memory

    # ========================================================
    # RETRIEVE
    # ========================================================

    def get(
        self,
        memory_id: str,
    ) -> Memory | None:

        data = self.store.load()

        raw = data["memories"].get(
            memory_id
        )

        if raw is None:
            return None

        return Memory.from_dict(raw)

    # ========================================================
    # UPDATE
    # ========================================================

    def update(
        self,
        memory_id: str,
        value: Any,
        memory_type=None,
    ) -> Memory | None:

        data = self.store.load()

        raw = data["memories"].get(
            memory_id
        )

        if raw is None:
            return None

        memory = Memory.from_dict(raw)

        memory.value = value

        if memory_type is not None:
            memory.type = (
                self._normalize_type(
                    memory_type
                )
            )

        memory.updated_at = utc_now()

        data["memories"][memory.id] = (
            memory.to_dict()
        )

        self.store.save(
            data["memories"]
        )

        return memory

    # ========================================================
    # DELETE
    # ========================================================

    def delete(
        self,
        memory_id: str,
    ) -> bool:

        data = self.store.load()

        if memory_id not in data["memories"]:
            return False

        del data["memories"][memory_id]

        self.store.save(
            data["memories"]
        )

        return True

    # ========================================================
    # EXISTS
    # ========================================================

    def exists(
        self,
        memory_id: str,
    ) -> bool:

        data = self.store.load()

        return (
            memory_id
            in data["memories"]
        )

    # ========================================================
    # LIST
    # ========================================================

    def list(
        self,
        memory_type=None,
    ) -> list[Memory]:

        data = self.store.load()

        memories = []

        requested_type = None

        if memory_type is not None:
            requested_type = (
                self._normalize_type(
                    memory_type
                )
            )

        for raw in data["memories"].values():

            memory = Memory.from_dict(raw)

            if (
                requested_type is not None
                and memory.type != requested_type
            ):
                continue

            memories.append(memory)

        memories.sort(
            key=lambda memory:
                memory.created_at
        )

        return memories

    # ========================================================
    # SEARCH
    # ========================================================

    def search(
        self,
        query: str,
        memory_type=None,
    ) -> list[Memory]:
        """
        Search memories using case-insensitive
        substring matching.

        Examples:

            manager.search("python")

            manager.search(
                "python",
                memory_type=MemoryType.FACT,
            )

        Search is performed against the string
        representation of the memory value.

        Results are returned in creation order.
        """

        if not isinstance(query, str):
            raise TypeError(
                "Search query must be a string."
            )

        query = query.strip()

        if not query:
            return []

        requested_type = None

        if memory_type is not None:
            requested_type = (
                self._normalize_type(
                    memory_type
                )
            )

        query_lower = query.casefold()

        results = []

        for memory in self.list():

            if (
                requested_type is not None
                and memory.type != requested_type
            ):
                continue

            value = str(memory.value)

            if query_lower in value.casefold():
                results.append(memory)

        return results

    # ========================================================
    # CLEAR
    # ========================================================

    def clear(self):
        self.store.clear()

    # ========================================================
    # COUNT
    # ========================================================

    def count(self) -> int:

        data = self.store.load()

        return len(
            data["memories"]
        )

    # ========================================================
    # INTERNAL
    # ========================================================

    @staticmethod
    def _generate_id() -> str:

        return (
            "mem_"
            + uuid4().hex
        )

    @staticmethod
    def _normalize_type(
        memory_type,
    ) -> MemoryType:

        if isinstance(
            memory_type,
            MemoryType,
        ):
            return memory_type

        try:
            return MemoryType(
                str(memory_type).lower()
            )

        except ValueError:

            valid = ", ".join(
                item.value
                for item in MemoryType
            )

            raise ValueError(
                f"Invalid memory type "
                f"'{memory_type}'. "
                f"Expected one of: {valid}"
            )