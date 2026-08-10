# The flat, import-and-go surface for memory.
#
# Everything here delegates to a shared MemoryManager, so callers that
# do not want to hold a manager can still remember and recall things:
#
#     from riya.memory import api
#     api.remember("RIYA is my AI operating system.")
#     api.search("RIYA")

from typing import Any

from riya.memory.manager import MemoryManager
from riya.memory.models import Memory, MemoryType


_manager = None


def get_manager() -> MemoryManager:
    """Return the shared manager, building it on first use."""

    global _manager

    if _manager is None:
        _manager = MemoryManager()

    return _manager


def reset_manager():
    """Drop the shared manager so the next call rebuilds it."""

    global _manager

    _manager = None


def remember(value: Any, memory_type=MemoryType.FACT) -> Memory:
    return get_manager().remember(value, memory_type)


def get(memory_id: str):
    return get_manager().get(memory_id)


def exists(memory_id: str) -> bool:
    return get_manager().exists(memory_id)


def update(memory_id: str, value: Any = None, memory_type=None):
    return get_manager().update(memory_id, value, memory_type)


def delete(memory_id: str) -> bool:
    return get_manager().delete(memory_id)


def list_memories(memory_type=None) -> list:
    return get_manager().list(memory_type)


def search(query: str, memory_type=None) -> list:
    return get_manager().search(query, memory_type)


def count() -> int:
    return get_manager().count()


def clear() -> bool:
    return get_manager().clear()


__all__ = [
    "clear",
    "count",
    "delete",
    "exists",
    "get",
    "get_manager",
    "list_memories",
    "remember",
    "reset_manager",
    "search",
    "update",
]
