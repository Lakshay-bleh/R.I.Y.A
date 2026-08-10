# Module-level helpers over the default MemoryStore.
#
# The real persistence lives in store.MemoryStore. This module only
# exists so callers that want plain functions do not have to build a
# store first, and so there is exactly one implementation to maintain.

from riya.memory.store import (
    DEFAULT_MEMORY_DIR,
    DEFAULT_MEMORY_FILE,
    MemoryStore,
)


MEMORY_DIR = DEFAULT_MEMORY_DIR
MEMORY_FILE = DEFAULT_MEMORY_FILE


def _default_store() -> MemoryStore:
    return MemoryStore()


def ensure_storage():
    """Create the memory file if it is not there yet."""

    _default_store()


def load_memories() -> dict:
    """Return the whole stored document."""

    return _default_store().load()


def save_memories(data: dict):
    """Write memory records to the default store."""

    memories = data.get("memories") if isinstance(data, dict) else None

    _default_store().save(memories or {})


def clear_memories():
    """Remove every stored memory."""

    _default_store().clear()
