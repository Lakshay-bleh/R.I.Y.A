from datetime import datetime, timedelta, timezone

import pytest

from riya.memory.manager import MemoryManager
from riya.memory.models import MemoryType
from riya.memory.store import MemoryStore


def make_manager(tmp_path, **kwargs):
    store = MemoryStore(
        path=tmp_path / "memory.json"
    )

    return MemoryManager(
        store=store,
        **kwargs,
    )


def past():
    return (
        datetime.now(timezone.utc)
        - timedelta(seconds=60)
    ).isoformat()


def future():
    return (
        datetime.now(timezone.utc)
        + timedelta(seconds=3600)
    ).isoformat()


# ============================================================
# SETTING EXPIRY
# ============================================================


def test_memory_has_no_expiry_by_default(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember("Forever.")

    assert memory.expires_at is None
    assert not memory.is_expired()


def test_remember_with_expires_in(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember(
        "Temporary.",
        expires_in=3600,
    )

    assert memory.expires_at is not None
    assert not memory.is_expired()


def test_remember_with_expires_at(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember(
        "Temporary.",
        expires_at=future(),
    )

    assert not memory.is_expired()


def test_expires_in_must_be_positive(tmp_path):
    manager = make_manager(tmp_path)

    with pytest.raises(ValueError):
        manager.remember("Bad.", expires_in=0)

    with pytest.raises(ValueError):
        manager.remember("Bad.", expires_in=-5)


def test_expires_in_must_be_a_number(tmp_path):
    manager = make_manager(tmp_path)

    with pytest.raises(ValueError):
        manager.remember("Bad.", expires_in="soon")


def test_cannot_pass_both_expiry_forms(tmp_path):
    manager = make_manager(tmp_path)

    with pytest.raises(ValueError):
        manager.remember(
            "Bad.",
            expires_at=future(),
            expires_in=60,
        )


def test_invalid_expires_at_fails(tmp_path):
    manager = make_manager(tmp_path)

    with pytest.raises(ValueError):
        manager.remember("Bad.", expires_at="not-a-date")


# ============================================================
# EXPIRED MEMORIES ARE HIDDEN
# ============================================================


def test_expired_memory_is_not_returned(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember(
        "Already gone.",
        expires_at=past(),
    )

    assert memory.is_expired()
    assert manager.get(memory.id) is None
    assert not manager.exists(memory.id)


def test_expired_memory_is_not_listed(tmp_path):
    manager = make_manager(tmp_path)

    manager.remember("Gone.", expires_at=past())
    live = manager.remember("Here.")

    memories = manager.list()

    assert len(memories) == 1
    assert memories[0].id == live.id


def test_expired_memory_is_not_counted(tmp_path):
    manager = make_manager(tmp_path)

    manager.remember("Gone.", expires_at=past())
    manager.remember("Here.")

    assert manager.count() == 1


def test_expired_memory_is_not_searchable(tmp_path):
    manager = make_manager(tmp_path)

    manager.remember(
        "Python is gone.",
        expires_at=past(),
    )

    assert manager.search("Python") == []


def test_expired_memory_tags_are_not_listed(tmp_path):
    manager = make_manager(tmp_path)

    manager.remember(
        "Gone.",
        expires_at=past(),
        tags=["ghost"],
    )

    assert manager.tags() == []


def test_expire_makes_a_memory_disappear(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember("Here for now.")

    assert manager.exists(memory.id)

    manager.expire(memory.id)

    assert not manager.exists(memory.id)


def test_expire_missing_memory(tmp_path):
    manager = make_manager(tmp_path)

    assert manager.expire("mem_missing") is None


def test_update_can_set_expiry(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember("Here.")

    manager.update(memory.id, expires_at=past())

    assert manager.get(memory.id) is None


def test_update_ignores_expired_memory(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember("Gone.", expires_at=past())

    assert manager.update(memory.id, "New value.") is None


# ============================================================
# CLEANUP
# ============================================================


def test_cleanup_removes_expired(tmp_path):
    manager = make_manager(tmp_path)

    manager.remember("Gone.", expires_at=past())
    manager.remember("Also gone.", expires_at=past())
    manager.remember("Here.")

    removed = manager.cleanup()

    assert removed == 2
    assert manager.count() == 1


def test_cleanup_with_nothing_expired(tmp_path):
    manager = make_manager(tmp_path)

    manager.remember("Here.")

    assert manager.cleanup() == 0


def test_cleanup_is_persisted(tmp_path):
    store_path = tmp_path / "memory.json"

    manager_one = MemoryManager(
        store=MemoryStore(path=store_path)
    )

    gone = manager_one.remember("Gone.", expires_at=past())
    manager_one.remember("Here.")

    manager_one.cleanup()

    manager_two = MemoryManager(
        store=MemoryStore(path=store_path)
    )

    assert manager_two.count() == 1
    assert manager_two.get(gone.id) is None


def test_expiry_survives_a_restart(tmp_path):
    store_path = tmp_path / "memory.json"

    manager_one = MemoryManager(
        store=MemoryStore(path=store_path)
    )

    memory = manager_one.remember(
        "Short lived.",
        expires_at=past(),
    )

    manager_two = MemoryManager(
        store=MemoryStore(path=store_path)
    )

    assert manager_two.get(memory.id) is None
    assert manager_two.cleanup() == 1


# ============================================================
# LIMITS
# ============================================================


def test_limit_must_be_valid(tmp_path):
    with pytest.raises(ValueError):
        make_manager(tmp_path, max_memories=0)

    with pytest.raises(ValueError):
        make_manager(tmp_path, max_memories="ten")


def test_no_limit_by_default(tmp_path):
    manager = make_manager(tmp_path)

    for index in range(20):
        manager.remember(f"memory-{index}")

    assert manager.count() == 20


def test_limit_caps_stored_memories(tmp_path):
    manager = make_manager(tmp_path, max_memories=3)

    for index in range(10):
        manager.remember(f"memory-{index}")

    assert manager.count() == 3


def test_limit_evicts_least_important_first(tmp_path):
    manager = make_manager(tmp_path, max_memories=2)

    important = manager.remember("Keep me.", importance=9)
    manager.remember("Drop me.", importance=1)
    newest = manager.remember("Also keep.", importance=5)

    remaining = {memory.id for memory in manager.list()}

    assert important.id in remaining
    assert newest.id in remaining
    assert len(remaining) == 2


def test_limit_prefers_dropping_expired(tmp_path):
    manager = make_manager(tmp_path, max_memories=2)

    manager.remember(
        "Expired but important.",
        importance=10,
        expires_at=past(),
    )

    first = manager.remember("Live one.", importance=1)
    second = manager.remember("Live two.", importance=1)

    remaining = {memory.id for memory in manager.list()}

    assert remaining == {first.id, second.id}


def test_limit_is_persisted(tmp_path):
    store_path = tmp_path / "memory.json"

    manager_one = MemoryManager(
        store=MemoryStore(path=store_path),
        max_memories=2,
    )

    for index in range(5):
        manager_one.remember(f"memory-{index}")

    manager_two = MemoryManager(
        store=MemoryStore(path=store_path)
    )

    assert manager_two.count() == 2


def test_limit_keeps_types_intact(tmp_path):
    manager = make_manager(tmp_path, max_memories=1)

    manager.remember("Low.", MemoryType.FACT, importance=1)
    kept = manager.remember(
        "High.",
        MemoryType.PREFERENCE,
        importance=9,
    )

    memories = manager.list()

    assert len(memories) == 1
    assert memories[0].id == kept.id
    assert memories[0].type == MemoryType.PREFERENCE
