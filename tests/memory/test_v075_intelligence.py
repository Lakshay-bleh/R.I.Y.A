from datetime import datetime, timedelta, timezone

import pytest

from riya.memory import embeddings, ranking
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


@pytest.fixture(autouse=True)
def default_embedder():
    """Never let one test's embedder leak into the next."""

    yield

    embeddings.set_embedder(None)


# ============================================================
# TOKENIZING
# ============================================================


def test_tokenize_lowercases_and_splits():
    assert embeddings.tokenize("Python IS Great!") == [
        "python",
        "great",
    ]


def test_tokenize_drops_stop_words():
    assert "the" not in embeddings.tokenize("the python")


def test_tokenize_keeps_stop_words_when_thats_all_there_is():
    assert embeddings.tokenize("the and of") == [
        "the",
        "and",
        "of",
    ]


def test_tokenize_handles_non_strings():
    assert embeddings.tokenize(12345) == ["12345"]
    assert embeddings.tokenize(None) == []


# ============================================================
# EMBEDDING
# ============================================================


def test_embed_returns_unit_vector():
    vector = embeddings.embed("python python riya")

    assert vector
    assert embeddings.magnitude(vector) == pytest.approx(1.0)


def test_embed_empty_text():
    assert embeddings.embed("") == {}


def test_repeated_words_weigh_more():
    vector = embeddings.embed("python python riya")

    assert vector["python"] > vector["riya"]


# ============================================================
# COSINE
# ============================================================


def test_identical_text_scores_one():
    assert embeddings.similarity(
        "python is useful",
        "python is useful",
    ) == pytest.approx(1.0)


def test_unrelated_text_scores_zero():
    assert embeddings.similarity(
        "python programming",
        "banana bread",
    ) == 0.0


def test_partial_overlap_scores_between():
    value = embeddings.similarity(
        "python is useful",
        "python is hard",
    )

    assert 0.0 < value < 1.0


def test_cosine_with_empty_vectors():
    assert embeddings.cosine({}, {"a": 1.0}) == 0.0
    assert embeddings.cosine({"a": 1.0}, {}) == 0.0


def test_cosine_is_symmetric():
    left = embeddings.embed("python riya memory")
    right = embeddings.embed("riya memory search")

    assert embeddings.cosine(left, right) == pytest.approx(
        embeddings.cosine(right, left)
    )


# ============================================================
# SWAPPABLE EMBEDDER
# ============================================================


def test_set_embedder_is_used():
    embeddings.set_embedder(lambda text: {"fixed": 1.0})

    assert embeddings.similarity("a", "b") == pytest.approx(1.0)


def test_embedder_can_return_a_sequence():
    embeddings.set_embedder(lambda text: [1.0, 0.0, 0.0])

    assert embeddings.similarity("a", "b") == pytest.approx(1.0)


def test_set_embedder_none_restores_default():
    embeddings.set_embedder(lambda text: {"fixed": 1.0})
    embeddings.set_embedder(None)

    assert embeddings.get_embedder() is embeddings.default_embed


def test_embedder_must_be_callable():
    with pytest.raises(ValueError):
        embeddings.set_embedder("not callable")


# ============================================================
# SCORING PARTS
# ============================================================


def test_importance_score_is_a_fraction(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember("Important.", importance=10)

    assert ranking.importance_score(memory) == pytest.approx(1.0)


def test_recency_halves_over_the_half_life(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember("Aging.")

    later = datetime.now(timezone.utc) + timedelta(
        seconds=ranking.DEFAULT_HALF_LIFE_SECONDS
    )

    value = ranking.recency_score(memory, now=later.isoformat())

    assert value == pytest.approx(0.5, abs=0.01)


def test_fresh_memory_is_fully_recent(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember("Brand new.")

    assert ranking.recency_score(memory) == pytest.approx(
        1.0,
        abs=0.01,
    )


def test_recency_rejects_bad_half_life(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember("Aging.")

    with pytest.raises(ValueError):
        ranking.recency_score(memory, half_life=0)


# ============================================================
# WEIGHTS
# ============================================================


def test_default_weights_sum_to_one():
    assert sum(ranking.DEFAULT_WEIGHTS.values()) == pytest.approx(1.0)


def test_unknown_weight_fails():
    with pytest.raises(ValueError):
        ranking.resolve_weights({"cleverness": 1.0})


def test_negative_weight_fails():
    with pytest.raises(ValueError):
        ranking.resolve_weights({"recency": -1.0})


def test_weights_can_be_partially_overridden():
    resolved = ranking.resolve_weights({"recency": 0.5})

    assert resolved["recency"] == 0.5
    assert resolved["similarity"] == ranking.DEFAULT_WEIGHTS["similarity"]


# ============================================================
# SCORE
# ============================================================


def test_score_stays_in_range(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember(
        "Python is useful.",
        importance=10,
    )

    value = ranking.score(memory, query="python")

    assert 0.0 <= value <= 1.0


def test_score_without_query_uses_remaining_signals(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember("Important.", importance=10)

    # Fresh and maximally important, so with similarity out of the
    # picture this should be near the top of the range.
    assert ranking.score(memory) > 0.9


def test_higher_importance_scores_higher(tmp_path):
    manager = make_manager(tmp_path)

    low = manager.remember("Python is useful.", importance=1)
    high = manager.remember("Python is useful.", importance=9)

    assert ranking.score(high, query="python") > ranking.score(
        low,
        query="python",
    )


# ============================================================
# SIMILARITY RETRIEVAL
# ============================================================


def test_similar_finds_related_memory(tmp_path):
    manager = make_manager(tmp_path)

    wanted = manager.remember(
        "I use Python every day for RIYA."
    )

    manager.remember("Bread is baked in an oven.")

    results = manager.similar("python riya")

    assert len(results) == 1
    assert results[0].id == wanted.id


def test_similar_does_not_need_exact_words(tmp_path):
    manager = make_manager(tmp_path)

    memory = manager.remember(
        "RIYA remembers things between sessions."
    )

    # No single phrase matches, but the words overlap.
    results = manager.similar("sessions remembers")

    assert results and results[0].id == memory.id


def test_similar_orders_by_closeness(tmp_path):
    manager = make_manager(tmp_path)

    closest = manager.remember("python memory")
    further = manager.remember(
        "python is one of many programming languages used widely"
    )

    results = manager.similar("python memory")

    assert results[0].id == closest.id
    assert results[1].id == further.id


def test_similar_returns_empty_for_no_overlap(tmp_path):
    manager = make_manager(tmp_path)

    manager.remember("Python is useful.")

    assert manager.similar("quantum chromodynamics") == []


def test_similar_respects_limit(tmp_path):
    manager = make_manager(tmp_path)

    for index in range(5):
        manager.remember(f"python memory {index}")

    assert len(manager.similar("python", limit=2)) == 2


def test_similar_respects_min_score(tmp_path):
    manager = make_manager(tmp_path)

    manager.remember("python")

    assert manager.similar("python", min_score=0.99)
    assert manager.similar("python memory riya", min_score=0.99) == []


def test_similar_respects_filters(tmp_path):
    manager = make_manager(tmp_path)

    fact = manager.remember(
        "Python is a language.",
        MemoryType.FACT,
    )

    manager.remember(
        "Python is my preference.",
        MemoryType.PREFERENCE,
    )

    results = manager.similar(
        "python",
        memory_type=MemoryType.FACT,
    )

    assert len(results) == 1
    assert results[0].id == fact.id


def test_similar_ignores_expired(tmp_path):
    manager = make_manager(tmp_path)

    gone = (
        datetime.now(timezone.utc) - timedelta(seconds=60)
    ).isoformat()

    manager.remember("Python is gone.", expires_at=gone)

    assert manager.similar("python") == []


def test_similar_rejects_non_string_query(tmp_path):
    manager = make_manager(tmp_path)

    with pytest.raises(TypeError):
        manager.similar(123)


def test_similar_with_blank_query(tmp_path):
    manager = make_manager(tmp_path)

    manager.remember("Python.")

    assert manager.similar("   ") == []


# ============================================================
# RANKING
# ============================================================


def test_rank_returns_pairs(tmp_path):
    manager = make_manager(tmp_path)

    manager.remember("Python is useful.")

    ranked = manager.rank("python")

    assert len(ranked) == 1

    memory, value = ranked[0]

    assert memory.value == "Python is useful."
    assert 0.0 <= value <= 1.0


def test_rank_orders_best_first(tmp_path):
    manager = make_manager(tmp_path)

    manager.remember("Bread and butter.", importance=0)
    wanted = manager.remember("Python is useful.", importance=9)

    ranked = manager.rank("python")

    assert ranked[0][0].id == wanted.id


def test_rank_respects_limit(tmp_path):
    manager = make_manager(tmp_path)

    for index in range(5):
        manager.remember(f"memory {index}")

    assert len(manager.rank(limit=2)) == 2


def test_rank_without_query_still_orders(tmp_path):
    manager = make_manager(tmp_path)

    manager.remember("Low.", importance=1)
    high = manager.remember("High.", importance=10)

    assert manager.rank()[0][0].id == high.id


def test_rank_rejects_bad_limit(tmp_path):
    manager = make_manager(tmp_path)

    with pytest.raises(ValueError):
        manager.rank(limit=-1)


def test_rank_reads_the_clock_once_per_call(tmp_path, monkeypatch):
    # Memories made microseconds apart used to be scored at slightly
    # different instants, so a pause mid-loop could reorder near-ties.
    # Make the clock jump on every read: the order must not depend on it.
    from datetime import datetime, timedelta, timezone

    from riya.memory import ranking

    manager = make_manager(tmp_path)

    for _ in range(6):
        manager.remember("identical", importance=5)

    start = datetime.now(timezone.utc)
    reads = {"count": 0}

    class JumpingClock(datetime):
        @classmethod
        def now(cls, tz=None):
            reads["count"] += 1
            return start + timedelta(seconds=300 * reads["count"])

    monkeypatch.setattr(ranking, "datetime", JumpingClock)

    ordered = manager.rank()

    assert reads["count"] == 1
    assert [m.updated_at for m, _ in ordered] == sorted(
        (m.updated_at for m, _ in ordered), reverse=True
    )


def test_rank_is_stable_for_ties(tmp_path):
    manager = make_manager(tmp_path)

    for index in range(5):
        manager.remember("identical", importance=5)

    first = [memory.id for memory, _ in manager.rank()]
    second = [memory.id for memory, _ in manager.rank()]

    assert first == second


# ============================================================
# CONTEXT SELECTION
# ============================================================


def test_context_fits_the_budget(tmp_path):
    manager = make_manager(tmp_path)

    for index in range(10):
        manager.remember(f"python memory number {index}")

    chosen = manager.context("python", budget=60)

    total = sum(len(str(memory.value)) for memory in chosen)

    assert total <= 60
    assert chosen


def test_context_prefers_relevant_memories(tmp_path):
    manager = make_manager(tmp_path)

    wanted = manager.remember("python memory")
    manager.remember("bread recipe")

    chosen = manager.context("python", budget=len("python memory"))

    assert len(chosen) == 1
    assert chosen[0].id == wanted.id


def test_context_skips_oversized_memories(tmp_path):
    manager = make_manager(tmp_path)

    manager.remember("x" * 500)
    small = manager.remember("python")

    chosen = manager.context("python", budget=10)

    assert [memory.id for memory in chosen] == [small.id]


def test_context_with_zero_budget(tmp_path):
    manager = make_manager(tmp_path)

    manager.remember("python")

    assert manager.context("python", budget=0) == []


def test_context_rejects_bad_budget(tmp_path):
    manager = make_manager(tmp_path)

    with pytest.raises(ValueError):
        manager.context("python", budget=-1)


def test_context_respects_min_score(tmp_path):
    manager = make_manager(tmp_path)

    manager.remember("bread recipe")

    assert manager.context(
        "python",
        budget=1000,
        min_score=0.9,
    ) == []
