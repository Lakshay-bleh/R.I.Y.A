import uuid

from riya.memory.models import Memory, MemoryType, utc_now
from riya.memory.store import MemoryStore


ID_PREFIX = "mem_"
ID_LENGTH = 12


def generate_id():
    """Return a new unique memory id."""

    return ID_PREFIX + uuid.uuid4().hex[:ID_LENGTH]


class MemoryManager:
    """The entry point for storing and recalling memories."""

    def __init__(self, store=None):
        self.store = store if store is not None else MemoryStore()
        self._memories = self._load()

    def _load(self):
        """Read every valid memory out of the store."""

        data = self.store.load() or {}
        records = data.get("memories") or {}

        memories = {}

        for record in records.values():
            try:
                memory = Memory.from_dict(record)

            except (ValueError, AttributeError):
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

    def remember(self, value, memory_type=MemoryType.FACT, metadata=None):
        """Store a new memory and return it."""

        if not isinstance(value, str) or not value.strip():
            raise ValueError(
                "Memory values must be non-empty strings."
            )

        timestamp = utc_now()

        memory = Memory(
            id=generate_id(),
            value=value,
            type=MemoryType.coerce(memory_type),
            created_at=timestamp,
            updated_at=timestamp,
            metadata=dict(metadata) if metadata else {},
        )

        self._memories[memory.id] = memory

        self._save()

        return memory

    def get(self, memory_id):
        """Return a memory by id, or None if it is unknown."""

        return self._memories.get(memory_id)

    def exists(self, memory_id):
        """Return True if a memory with this id is stored."""

        return memory_id in self._memories

    def update(self, memory_id, value=None, memory_type=None, metadata=None):
        """Update a memory in place and return it, or None if missing."""

        memory = self._memories.get(memory_id)

        if memory is None:
            return None

        if value is not None:
            if not isinstance(value, str) or not value.strip():
                raise ValueError(
                    "Memory values must be non-empty strings."
                )

            memory.value = value

        if memory_type is not None:
            memory.type = MemoryType.coerce(memory_type)

        if metadata is not None:
            memory.metadata = dict(metadata)

        memory.updated_at = utc_now()

        self._save()

        return memory

    def delete(self, memory_id):
        """Delete a memory. Returns True if something was deleted."""

        if memory_id not in self._memories:
            return False

        del self._memories[memory_id]

        self._save()

        return True

    def list(self, memory_type=None):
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

    def count(self, memory_type=None):
        """Return how many memories are stored."""

        return len(self.list(memory_type))

    def clear(self):
        """Delete every memory."""

        self._memories = {}

        self.store.clear()

        return True
