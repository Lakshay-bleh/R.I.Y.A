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
# BASIC SEARCH
# ============================================================

def test_search_finds_memory(tmp_path):

    manager = make_manager(tmp_path)

    memory = manager.remember(
        "I use Python every day."
    )

    results = manager.search("Python")

    assert len(results) == 1
    assert results[0].id == memory.id


def test_search_is_case_insensitive(tmp_path):

    manager = make_manager(tmp_path)

    memory = manager.remember(
        "Python is useful."
    )

    results = manager.search("PYTHON")

    assert len(results) == 1
    assert results[0].id == memory.id


def test_search_matches_partial_text(tmp_path):

    manager = make_manager(tmp_path)

    memory = manager.remember(
        "I am building an AI operating system."
    )

    results = manager.search("operating")

    assert len(results) == 1
    assert results[0].id == memory.id


# ============================================================
# MULTIPLE RESULTS
# ============================================================

def test_search_returns_multiple_memories(tmp_path):

    manager = make_manager(tmp_path)

    manager.remember(
        "Python is useful."
    )

    manager.remember(
        "I use Python for RIYA."
    )

    manager.remember(
        "JavaScript is also useful."
    )

    results = manager.search("Python")

    assert len(results) == 2


# ============================================================
# NO RESULTS
# ============================================================

def test_search_returns_empty_when_not_found(tmp_path):

    manager = make_manager(tmp_path)

    manager.remember(
        "Python is useful."
    )

    results = manager.search(
        "Rust"
    )

    assert results == []


def test_search_empty_query_returns_empty(tmp_path):

    manager = make_manager(tmp_path)

    manager.remember(
        "Python is useful."
    )

    assert manager.search("") == []
    assert manager.search("   ") == []


# ============================================================
# MEMORY TYPE FILTER
# ============================================================

def test_search_by_memory_type(tmp_path):

    manager = make_manager(tmp_path)

    fact = manager.remember(
        "Python is a programming language.",
        MemoryType.FACT,
    )

    manager.remember(
        "I prefer Python.",
        MemoryType.PREFERENCE,
    )

    results = manager.search(
        "Python",
        memory_type=MemoryType.FACT,
    )

    assert len(results) == 1
    assert results[0].id == fact.id
    assert results[0].type == MemoryType.FACT


def test_search_by_memory_type_string(tmp_path):

    manager = make_manager(tmp_path)

    manager.remember(
        "I prefer dark mode.",
        MemoryType.PREFERENCE,
    )

    results = manager.search(
        "dark",
        memory_type="preference",
    )

    assert len(results) == 1
    assert (
        results[0].type
        == MemoryType.PREFERENCE
    )


# ============================================================
# VALUE TYPES
# ============================================================

def test_search_non_string_value(tmp_path):

    manager = make_manager(tmp_path)

    memory = manager.remember(
        12345
    )

    results = manager.search("123")

    assert len(results) == 1
    assert results[0].id == memory.id


# ============================================================
# PERSISTENCE
# ============================================================

def test_search_persists_between_managers(tmp_path):

    store_path = tmp_path / "memory.json"

    manager_one = MemoryManager(
        store=MemoryStore(
            path=store_path
        )
    )

    memory = manager_one.remember(
        "RIYA remembers Python."
    )

    manager_two = MemoryManager(
        store=MemoryStore(
            path=store_path
        )
    )

    results = manager_two.search(
        "Python"
    )

    assert len(results) == 1
    assert results[0].id == memory.id


# ============================================================
# INVALID QUERY
# ============================================================

def test_search_rejects_non_string_query(tmp_path):

    manager = make_manager(tmp_path)

    try:
        manager.search(123)
        assert False
    except TypeError:
        assert True