import time

import pytest

from riya.memory.manager import MemoryManager
from riya.memory.models import MemoryType


# ============================================================
# TEST STORE
# ============================================================


def test_remember():
    manager = MemoryManager()

    memory = manager.remember(
        "RIYA is my AI operating system."
    )

    assert memory is not None
    assert memory.id.startswith("mem_")
    assert memory.value == (
        "RIYA is my AI operating system."
    )
    assert memory.type == MemoryType.FACT
    assert memory.created_at
    assert memory.updated_at


# ============================================================
# GET
# ============================================================


def test_get_memory():
    manager = MemoryManager()

    memory = manager.remember(
        "Python is useful."
    )

    result = manager.get(
        memory.id
    )

    assert result is not None
    assert result.id == memory.id
    assert result.value == "Python is useful."
    assert result.type == MemoryType.FACT


def test_get_missing_memory():
    manager = MemoryManager()

    result = manager.get(
        "mem_does_not_exist"
    )

    assert result is None


# ============================================================
# UPDATE
# ============================================================


def test_update_memory():
    manager = MemoryManager()

    memory = manager.remember(
        "I like Python."
    )

    old_updated_at = memory.updated_at

    time.sleep(0.001)

    updated = manager.update(
        memory.id,
        "I really like Python.",
    )

    assert updated is not None
    assert updated.id == memory.id
    assert updated.value == (
        "I really like Python."
    )

    assert updated.updated_at >= old_updated_at


def test_update_memory_type():
    manager = MemoryManager()

    memory = manager.remember(
        "Use dark mode.",
        memory_type=MemoryType.PREFERENCE,
    )

    updated = manager.update(
        memory.id,
        "Use light mode.",
        memory_type=MemoryType.FACT,
    )

    assert updated is not None
    assert updated.value == "Use light mode."
    assert updated.type == MemoryType.FACT


def test_update_missing_memory():
    manager = MemoryManager()

    result = manager.update(
        "mem_missing",
        "something",
    )

    assert result is None


# ============================================================
# DELETE
# ============================================================


def test_delete_memory():
    manager = MemoryManager()

    memory = manager.remember(
        "Temporary memory."
    )

    assert manager.exists(
        memory.id
    )

    result = manager.delete(
        memory.id
    )

    assert result is True
    assert not manager.exists(
        memory.id
    )
    assert manager.get(
        memory.id
    ) is None


def test_delete_missing_memory():
    manager = MemoryManager()

    result = manager.delete(
        "mem_missing"
    )

    assert result is False


# ============================================================
# EXISTS
# ============================================================


def test_exists():
    manager = MemoryManager()

    memory = manager.remember(
        "Existence test."
    )

    assert manager.exists(
        memory.id
    )

    assert not manager.exists(
        "mem_missing"
    )


# ============================================================
# LIST
# ============================================================


def test_list_memories():
    manager = MemoryManager()

    manager.remember(
        "Memory one."
    )

    manager.remember(
        "Memory two."
    )

    memories = manager.list()

    assert len(memories) == 2

    values = [
        memory.value
        for memory in memories
    ]

    assert "Memory one." in values
    assert "Memory two." in values


def test_list_by_memory_type():
    manager = MemoryManager()

    manager.remember(
        "I like dark mode.",
        memory_type=MemoryType.PREFERENCE,
    )

    manager.remember(
        "Python is a programming language.",
        memory_type=MemoryType.FACT,
    )

    manager.remember(
        "I prefer terminal applications.",
        memory_type=MemoryType.PREFERENCE,
    )

    preferences = manager.list(
        memory_type=MemoryType.PREFERENCE
    )

    assert len(preferences) == 2

    for memory in preferences:
        assert memory.type == MemoryType.PREFERENCE


def test_list_empty():
    manager = MemoryManager()

    memories = manager.list()

    assert memories == []


# ============================================================
# CLEAR
# ============================================================


def test_clear_memories():
    manager = MemoryManager()

    manager.remember(
        "Memory one."
    )

    manager.remember(
        "Memory two."
    )

    assert manager.count() == 2

    manager.clear()

    assert manager.count() == 0
    assert manager.list() == []


# ============================================================
# COUNT
# ============================================================


def test_count():
    manager = MemoryManager()

    assert manager.count() == 0

    manager.remember(
        "One."
    )

    assert manager.count() == 1

    manager.remember(
        "Two."
    )

    assert manager.count() == 2


# ============================================================
# UNIQUE IDS
# ============================================================


def test_memory_ids_are_unique():
    manager = MemoryManager()

    first = manager.remember(
        "First memory."
    )

    second = manager.remember(
        "Second memory."
    )

    assert first.id != second.id


def test_memory_id_format():
    manager = MemoryManager()

    memory = manager.remember(
        "ID test."
    )

    assert memory.id.startswith(
        "mem_"
    )

    assert len(memory.id) > len(
        "mem_"
    )


# ============================================================
# MEMORY TYPES
# ============================================================


def test_default_memory_type():
    manager = MemoryManager()

    memory = manager.remember(
        "Default type."
    )

    assert memory.type == MemoryType.FACT


def test_memory_type_enum():
    manager = MemoryManager()

    memory = manager.remember(
        "Preference test.",
        memory_type=MemoryType.PREFERENCE,
    )

    assert memory.type == MemoryType.PREFERENCE


def test_memory_type_string():
    manager = MemoryManager()

    memory = manager.remember(
        "String type test.",
        memory_type="fact",
    )

    assert memory.type == MemoryType.FACT


def test_invalid_memory_type():
    manager = MemoryManager()

    with pytest.raises(ValueError):
        manager.remember(
            "Invalid type.",
            memory_type="not_a_real_type",
        )


# ============================================================
# TIMESTAMPS
# ============================================================


def test_memory_has_timestamps():
    manager = MemoryManager()

    memory = manager.remember(
        "Timestamp test."
    )

    assert memory.created_at
    assert memory.updated_at


def test_created_at_does_not_change_on_update():
    manager = MemoryManager()

    memory = manager.remember(
        "Timestamp update test."
    )

    created_at = memory.created_at

    time.sleep(0.001)

    updated = manager.update(
        memory.id,
        "Updated timestamp test.",
    )

    assert updated is not None
    assert updated.created_at == created_at


# ============================================================
# PERSISTENCE
# ============================================================


def test_memory_persists_between_managers():
    manager_one = MemoryManager()

    memory = manager_one.remember(
        "Persistent memory."
    )

    memory_id = memory.id

    # Create a completely new manager.
    manager_two = MemoryManager()

    result = manager_two.get(
        memory_id
    )

    assert result is not None
    assert result.id == memory_id
    assert result.value == (
        "Persistent memory."
    )


def test_updated_memory_persists():
    manager_one = MemoryManager()

    memory = manager_one.remember(
        "Original value."
    )

    manager_one.update(
        memory.id,
        "Updated value.",
    )

    manager_two = MemoryManager()

    result = manager_two.get(
        memory.id
    )

    assert result is not None
    assert result.value == (
        "Updated value."
    )


def test_deleted_memory_stays_deleted():
    manager_one = MemoryManager()

    memory = manager_one.remember(
        "Delete persistence test."
    )

    manager_one.delete(
        memory.id
    )

    manager_two = MemoryManager()

    assert manager_two.get(
        memory.id
    ) is None


# ============================================================
# STORE INJECTION
# ============================================================


def test_custom_store_is_used():
    class FakeStore:

        def __init__(self):
            self.data = {
                "memories": {}
            }

        def load(self):
            return self.data

        def save(self, memories):
            self.data["memories"] = memories

        def clear(self):
            self.data["memories"] = {}

    store = FakeStore()

    manager = MemoryManager(
        store=store
    )

    memory = manager.remember(
        "Custom store memory."
    )

    assert memory.id in (
        store.data["memories"]
    )

    result = manager.get(
        memory.id
    )

    assert result is not None
    assert result.value == (
        "Custom store memory."
    )
