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
    normalize_expiry,
    normalize_importance,
    normalize_tags,
    parse_timestamp,
    utc_now,
)

from riya.memory import embeddings, ranking
from riya.memory.store import MemoryStore


ID_PREFIX = "mem_"
ID_LENGTH = 12


class MemoryManager:

    def __init__(self, store=None, max_memories=None):
        self.store = (
            store
            if store is not None
            else MemoryStore()
        )

        self.max_memories = self._validate_limit(max_memories)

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
    def _validate_limit(max_memories):
        """A limit is either None (unbounded) or a positive int."""

        if max_memories is None:
            return None

        if isinstance(max_memories, bool) or not isinstance(
            max_memories, int
        ):
            raise ValueError(
                "max_memories must be an integer or None."
            )

        if max_memories < 1:
            raise ValueError(
                "max_memories must be at least 1."
            )

        return max_memories

    def _live(self) -> list:
        """Every memory that has not expired yet."""

        return [
            memory
            for memory in self._memories.values()
            if not memory.is_expired()
        ]

    def _enforce_limit(self) -> int:
        """Drop the least valuable memories until we are under the limit.

        Expired memories go first. After that the lowest importance
        loses, and ties are broken by the oldest update.
        """

        if self.max_memories is None:
            return 0

        removed = 0

        if len(self._memories) > self.max_memories:
            for memory in list(self._memories.values()):
                if len(self._memories) <= self.max_memories:
                    break

                if memory.is_expired():
                    del self._memories[memory.id]
                    removed += 1

        if len(self._memories) <= self.max_memories:
            return removed

        ordered = sorted(
            self._memories.values(),
            key=lambda memory: (
                memory.importance,
                parse_timestamp(memory.updated_at),
            ),
        )

        surplus = len(self._memories) - self.max_memories

        for memory in ordered[:surplus]:
            del self._memories[memory.id]
            removed += 1

        return removed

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
        expires_at=None,
        expires_in=None,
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
            expires_at=normalize_expiry(
                expires_at=expires_at,
                expires_in=expires_in,
            ),
        )

        self._memories[memory.id] = memory

        self._enforce_limit()

        self._save()

        return memory

    # ========================================================
    # READ
    # ========================================================

    def get(self, memory_id: str):
        """Return a memory by id, or None if unknown or expired."""

        memory = self._memories.get(memory_id)

        if memory is None or memory.is_expired():
            return None

        return memory

    def exists(self, memory_id: str) -> bool:
        """Return True if a live memory with this id is stored."""

        return self.get(memory_id) is not None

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

        memories = self._live()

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

        for memory in self._live():
            seen.update(memory.tags)

        return sorted(seen)

    def count(self) -> int:
        """Return how many live memories are stored."""

        return len(self._live())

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
    # INTELLIGENCE
    # ========================================================

    def similar(
        self,
        query: str,
        limit=None,
        min_score=0.0,
        memory_type=None,
        tags=None,
        min_importance=None,
    ) -> list:
        """Return memories that resemble the query, closest first.

        Unlike search(), this does not need the query to appear
        verbatim: it compares embeddings, so overlapping wording is
        enough. Results below min_score are dropped.
        """

        if not isinstance(query, str):
            raise TypeError(
                "Search queries must be strings."
            )

        if not query.strip():
            return []

        candidates = self.list(
            memory_type,
            tags=tags,
            min_importance=min_importance,
        )

        query_vector = embeddings.embed(query)

        scored = []

        for memory in candidates:
            value = embeddings.cosine(
                embeddings.embed(memory.value),
                query_vector,
            )

            # Zero similarity means nothing in common at all.
            if value <= 0.0 or value < min_score:
                continue

            scored.append((memory, value))

        scored.sort(
            key=lambda pair: (-pair[1], pair[0].id)
        )

        if limit is not None:
            if isinstance(limit, bool) or not isinstance(limit, int):
                raise ValueError(
                    "limit must be an integer or None."
                )

            scored = scored[:limit]

        return [memory for memory, _ in scored]

    def rank(
        self,
        query=None,
        limit=None,
        memory_type=None,
        tags=None,
        min_importance=None,
    ) -> list:
        """Return (memory, score) pairs, most relevant first."""

        return ranking.rank(
            self.list(
                memory_type,
                tags=tags,
                min_importance=min_importance,
            ),
            query=query,
            limit=limit,
        )

    def context(
        self,
        query=None,
        budget=ranking.DEFAULT_CONTEXT_BUDGET,
        memory_type=None,
        tags=None,
        min_importance=None,
        min_score=0.0,
    ) -> list:
        """Return the best memories that fit in a character budget."""

        return ranking.select_context(
            self.list(
                memory_type,
                tags=tags,
                min_importance=min_importance,
            ),
            query=query,
            budget=budget,
            min_score=min_score,
        )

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
        expires_at=None,
        expires_in=None,
    ):
        """Update a memory in place and return it, or None if missing."""

        memory = self.get(memory_id)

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

        if expires_at is not None or expires_in is not None:
            memory.expires_at = normalize_expiry(
                expires_at=expires_at,
                expires_in=expires_in,
            )

        memory.updated_at = utc_now()

        self._save()

        return memory

    def add_tag(self, memory_id: str, tag: str):
        """Add one tag to a memory. Returns the memory, or None."""

        memory = self.get(memory_id)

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

        memory = self.get(memory_id)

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

    def expire(self, memory_id: str):
        """Expire a memory right now. Returns the memory, or None."""

        memory = self.get(memory_id)

        if memory is None:
            return None

        memory.expires_at = utc_now()

        memory.updated_at = memory.expires_at

        self._save()

        return memory

    def cleanup(self) -> int:
        """Permanently remove expired memories. Returns how many went."""

        expired = [
            memory.id
            for memory in self._memories.values()
            if memory.is_expired()
        ]

        for memory_id in expired:
            del self._memories[memory_id]

        if expired:
            self._save()

        return len(expired)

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
