import pytest

from riya.memory.manager import MemoryManager
from riya.memory.models import MemoryType
from riya.memory.store import MemoryStore


def make_manager(tmp_path):
    store = MemoryStore(
        path=tmp_path / "memory.json"
    )

    return MemoryManager(
        store=store
    )


# ============================================================
# DEFAULTS
# ============================================================


def test_defaults(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember(
        "Plain memory."
    )

    assert memory.importance == 0
    assert memory.tags == []
    assert memory.metadata == {}


# ============================================================
# IMPORTANCE
# ============================================================


def test_remember_with_importance(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember(
        "This matters.",
        importance=7,
    )

    assert memory.importance == 7


def test_set_importance(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember("Later.")

    updated = manager.set_importance(
        memory.id,
        9,
    )

    assert updated is not None
    assert updated.importance == 9


def test_set_importance_missing_memory(tmp_path):
    manager = make_manager(tmp_path)

    assert manager.set_importance("mem_missing", 3) is None


def test_importance_out_of_range_fails(tmp_path):
    manager = make_manager(tmp_path)

    with pytest.raises(ValueError):
        manager.remember("Too high.", importance=11)

    with pytest.raises(ValueError):
        manager.remember("Negative.", importance=-1)


def test_importance_must_be_integer(tmp_path):
    manager = make_manager(tmp_path)

    with pytest.raises(ValueError):
        manager.remember("Not a number.", importance="high")

    with pytest.raises(ValueError):
        manager.remember("No booleans.", importance=True)


def test_list_by_min_importance(tmp_path):
    manager = make_manager(tmp_path)

    manager.remember("Low.", importance=1)
    high = manager.remember("High.", importance=8)

    results = manager.list(min_importance=5)

    assert len(results) == 1
    assert results[0].id == high.id


# ============================================================
# TAGS
# ============================================================


def test_remember_with_tags(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember(
        "Tagged memory.",
        tags=["Python", "riya"],
    )

    assert memory.tags == ["python", "riya"]


def test_tags_are_deduplicated(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember(
        "Duplicate tags.",
        tags=["python", "PYTHON", " python "],
    )

    assert memory.tags == ["python"]


def test_single_tag_string_is_accepted(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember(
        "One tag.",
        tags="python",
    )

    assert memory.tags == ["python"]


def test_non_string_tag_fails(tmp_path):
    manager = make_manager(tmp_path)

    with pytest.raises(ValueError):
        manager.remember("Bad tag.", tags=[123])


def test_add_tag(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember("Untagged.")

    updated = manager.add_tag(memory.id, "riya")

    assert updated is not None
    assert updated.tags == ["riya"]


def test_add_tag_is_idempotent(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember("Untagged.", tags=["riya"])

    updated = manager.add_tag(memory.id, "RIYA")

    assert updated.tags == ["riya"]


def test_remove_tag(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember(
        "Tagged.",
        tags=["python", "riya"],
    )

    updated = manager.remove_tag(memory.id, "python")

    assert updated.tags == ["riya"]


def test_remove_missing_tag_is_harmless(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember("Tagged.", tags=["riya"])

    updated = manager.remove_tag(memory.id, "rust")

    assert updated.tags == ["riya"]


def test_tag_helpers_on_missing_memory(tmp_path):
    manager = make_manager(tmp_path)

    assert manager.add_tag("mem_missing", "x") is None
    assert manager.remove_tag("mem_missing", "x") is None


def test_has_tag(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember("Tagged.", tags=["riya"])

    assert memory.has_tag("RIYA")
    assert not memory.has_tag("rust")


def test_list_by_tag(tmp_path):
    manager = make_manager(tmp_path)

    tagged = manager.remember("Tagged.", tags=["riya"])
    manager.remember("Untagged.")

    results = manager.list(tags=["riya"])

    assert len(results) == 1
    assert results[0].id == tagged.id


def test_list_by_tag_requires_all_tags(tmp_path):
    manager = make_manager(tmp_path)

    both = manager.remember(
        "Both tags.",
        tags=["python", "riya"],
    )

    manager.remember("One tag.", tags=["python"])

    results = manager.list(tags=["python", "riya"])

    assert len(results) == 1
    assert results[0].id == both.id


def test_manager_tags_listing(tmp_path):
    manager = make_manager(tmp_path)

    manager.remember("A.", tags=["riya", "python"])
    manager.remember("B.", tags=["rust"])

    assert manager.tags() == ["python", "riya", "rust"]


# ============================================================
# METADATA
# ============================================================


def test_remember_with_metadata(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember(
        "With metadata.",
        metadata={"source": "cli"},
    )

    assert memory.metadata == {"source": "cli"}


def test_update_metadata(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember("Plain.")

    updated = manager.update(
        memory.id,
        metadata={"source": "test"},
    )

    assert updated.metadata == {"source": "test"}


def test_metadata_is_copied_not_shared(tmp_path):
    manager = make_manager(tmp_path)

    original = {"source": "cli"}

    memory = manager.remember(
        "Copied metadata.",
        metadata=original,
    )

    original["source"] = "changed"

    assert memory.metadata == {"source": "cli"}


# ============================================================
# COMBINED FILTERS
# ============================================================


def test_filters_combine(tmp_path):
    manager = make_manager(tmp_path)

    wanted = manager.remember(
        "Python is useful.",
        MemoryType.FACT,
        importance=8,
        tags=["python"],
    )

    manager.remember(
        "Python is useful.",
        MemoryType.FACT,
        importance=1,
        tags=["python"],
    )

    manager.remember(
        "Python preference.",
        MemoryType.PREFERENCE,
        importance=9,
        tags=["python"],
    )

    results = manager.list(
        memory_type=MemoryType.FACT,
        tags=["python"],
        min_importance=5,
    )

    assert len(results) == 1
    assert results[0].id == wanted.id


def test_search_respects_tag_and_importance(tmp_path):
    manager = make_manager(tmp_path)

    wanted = manager.remember(
        "Python is useful.",
        importance=9,
        tags=["python"],
    )

    manager.remember(
        "Python is also useful.",
        importance=1,
        tags=["python"],
    )

    results = manager.search(
        "python",
        tags=["python"],
        min_importance=5,
    )

    assert len(results) == 1
    assert results[0].id == wanted.id


# ============================================================
# PERSISTENCE
# ============================================================


def test_metadata_fields_persist(tmp_path):
    store_path = tmp_path / "memory.json"

    manager_one = MemoryManager(
        store=MemoryStore(path=store_path)
    )

    memory = manager_one.remember(
        "Persisted with extras.",
        importance=6,
        tags=["riya", "memory"],
        metadata={"source": "test"},
    )

    manager_two = MemoryManager(
        store=MemoryStore(path=store_path)
    )

    restored = manager_two.get(memory.id)

    assert restored is not None
    assert restored.importance == 6
    assert restored.tags == ["riya", "memory"]
    assert restored.metadata == {"source": "test"}


def test_old_records_without_extras_still_load(tmp_path):
    """Records written before v0.7.3 have no importance/tags/metadata."""

    store_path = tmp_path / "memory.json"

    store = MemoryStore(path=store_path)

    store.save(
        {
            "mem_legacy": {
                "id": "mem_legacy",
                "type": "fact",
                "value": "Written by an older RIYA.",
                "created_at": "2026-01-01T00:00:00+00:00",
                "updated_at": "2026-01-01T00:00:00+00:00",
            }
        }
    )

    manager = MemoryManager(
        store=MemoryStore(path=store_path)
    )

    restored = manager.get("mem_legacy")

    assert restored is not None
    assert restored.importance == 0
    assert restored.tags == []
    assert restored.metadata == {}
