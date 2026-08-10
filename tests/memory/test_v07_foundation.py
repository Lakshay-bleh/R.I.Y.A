from riya.memory.manager import MemoryManager
from riya.memory.models import MemoryType
from riya.memory.store import MemoryStore


def make_manager(tmp_path):
    store = MemoryStore(
        path=tmp_path / "memory.json"
    )
    return MemoryManager(store=store)


def test_remember_creates_memory(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember(
        "My name is Lakshay."
    )

    assert memory is not None
    assert memory.id.startswith("mem_")
    assert memory.value == "My name is Lakshay."
    assert memory.type == MemoryType.FACT


def test_remember_generates_unique_ids(tmp_path):
    manager = make_manager(tmp_path)

    first = manager.remember("first")
    second = manager.remember("second")

    assert first.id != second.id


def test_get_memory(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember(
        "Python is my language."
    )

    result = manager.get(memory.id)

    assert result is not None
    assert result.id == memory.id
    assert result.value == "Python is my language."


def test_get_missing_memory(tmp_path):
    manager = make_manager(tmp_path)

    result = manager.get(
        "mem_does_not_exist"
    )

    assert result is None


def test_exists(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember(
        "RIYA is my project."
    )

    assert manager.exists(memory.id)


def test_missing_memory_does_not_exist(tmp_path):
    manager = make_manager(tmp_path)

    assert not manager.exists("mem_missing")


def test_update_memory(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember(
        "I use Python."
    )

    updated = manager.update(
        memory.id,
        "I use Python and PyTorch."
    )

    assert updated is not None
    assert updated.id == memory.id
    assert updated.value == "I use Python and PyTorch."


def test_update_missing_memory(tmp_path):
    manager = make_manager(tmp_path)

    result = manager.update(
        "mem_missing",
        "value"
    )

    assert result is None


def test_delete_memory(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember(
        "temporary memory"
    )

    assert manager.exists(memory.id)

    result = manager.delete(memory.id)

    assert result is True
    assert not manager.exists(memory.id)


def test_delete_missing_memory(tmp_path):
    manager = make_manager(tmp_path)

    result = manager.delete("mem_missing")

    assert result is False


def test_list_memories(tmp_path):
    manager = make_manager(tmp_path)

    manager.remember("one")
    manager.remember("two")
    manager.remember("three")

    memories = manager.list()

    assert len(memories) == 3


def test_list_by_type(tmp_path):
    manager = make_manager(tmp_path)

    fact = manager.remember(
        "Python is useful.",
        MemoryType.FACT,
    )

    preference = manager.remember(
        "I prefer Python.",
        MemoryType.PREFERENCE,
    )

    facts = manager.list(MemoryType.FACT)

    assert len(facts) == 1
    assert facts[0].id == fact.id

    preferences = manager.list(
        MemoryType.PREFERENCE
    )

    assert len(preferences) == 1
    assert preferences[0].id == preference.id


def test_count(tmp_path):
    manager = make_manager(tmp_path)

    assert manager.count() == 0

    manager.remember("one")

    assert manager.count() == 1

    manager.remember("two")

    assert manager.count() == 2


def test_clear(tmp_path):
    manager = make_manager(tmp_path)

    manager.remember("one")
    manager.remember("two")

    assert manager.count() == 2

    manager.clear()

    assert manager.count() == 0


def test_memory_type_can_be_string(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember(
        "I like dark mode.",
        "preference",
    )

    assert memory.type == MemoryType.PREFERENCE


def test_invalid_memory_type_fails(tmp_path):
    manager = make_manager(tmp_path)

    import pytest

    with pytest.raises(ValueError):
        manager.remember(
            "invalid",
            "not-a-real-type",
        )


def test_memory_persists(tmp_path):
    store_path = tmp_path / "memory.json"

    manager1 = MemoryManager(
        store=MemoryStore(path=store_path)
    )

    memory = manager1.remember(
        "This must survive restart."
    )

    manager2 = MemoryManager(
        store=MemoryStore(path=store_path)
    )

    restored = manager2.get(memory.id)

    assert restored is not None
    assert restored.id == memory.id
    assert restored.value == "This must survive restart."


def test_count_persists(tmp_path):
    store_path = tmp_path / "memory.json"

    manager1 = MemoryManager(
        store=MemoryStore(path=store_path)
    )

    manager1.remember("one")
    manager1.remember("two")

    manager2 = MemoryManager(
        store=MemoryStore(path=store_path)
    )

    assert manager2.count() == 2


def test_all_memory_types(tmp_path):
    manager = make_manager(tmp_path)

    for memory_type in MemoryType:
        memory = manager.remember(
            f"memory-{memory_type.value}",
            memory_type,
        )

        assert memory.type == memory_type

    assert manager.count() == len(
        list(MemoryType)
    )
