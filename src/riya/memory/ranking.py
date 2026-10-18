# Deciding which memories matter right now.
#
# Three things make a memory worth surfacing: it looks like what was
# asked for, it was marked important, and it is recent. Ranking mixes
# those into one score so retrieval and context selection agree.

from datetime import datetime, timezone

from riya.memory import embeddings
from riya.memory.models import MAX_IMPORTANCE, parse_timestamp


# How the three signals are mixed. They sum to 1.0 so a score stays
# inside 0.0 - 1.0 and thresholds mean the same thing everywhere.
DEFAULT_WEIGHTS = {
    "similarity": 0.60,
    "importance": 0.25,
    "recency": 0.15,
}

# A memory untouched for this long counts as half as recent.
DEFAULT_HALF_LIFE_SECONDS = 7 * 24 * 60 * 60

# How much text select_context() is allowed to hand back.
DEFAULT_CONTEXT_BUDGET = 1000


def resolve_weights(weights=None) -> dict:
    """Return usable weights, falling back to the defaults per key."""

    resolved = dict(DEFAULT_WEIGHTS)

    if not weights:
        return resolved

    if not isinstance(weights, dict):
        raise ValueError(
            "Weights must be a dictionary."
        )

    unknown = set(weights) - set(DEFAULT_WEIGHTS)

    if unknown:
        raise ValueError(
            f"Unknown ranking weights: {sorted(unknown)}"
        )

    for key, value in weights.items():
        if isinstance(value, bool) or not isinstance(
            value, (int, float)
        ):
            raise ValueError(
                f"Weight {key!r} must be a number."
            )

        if value < 0:
            raise ValueError(
                f"Weight {key!r} cannot be negative."
            )

        resolved[key] = float(value)

    if not sum(resolved.values()):
        raise ValueError(
            "At least one ranking weight must be above zero."
        )

    return resolved


def importance_score(memory) -> float:
    """Return importance as a 0.0 - 1.0 fraction."""

    return memory.importance / MAX_IMPORTANCE


def recency_score(
    memory,
    now=None,
    half_life=DEFAULT_HALF_LIFE_SECONDS,
) -> float:
    """Return a 0.0 - 1.0 score that halves every half_life seconds."""

    if half_life <= 0:
        raise ValueError(
            "half_life must be greater than zero."
        )

    moment = (
        parse_timestamp(now)
        if now is not None
        else datetime.now(timezone.utc)
    )

    try:
        updated = parse_timestamp(memory.updated_at)

    except ValueError:
        return 0.0

    age = (moment - updated).total_seconds()

    if age <= 0:
        return 1.0

    return 0.5 ** (age / half_life)


def similarity_score(memory, query_vector) -> float:
    """Return how much a memory's value looks like the query."""

    if not query_vector:
        return 0.0

    return embeddings.cosine(
        embeddings.embed(memory.value),
        query_vector,
    )


def score(
    memory,
    query=None,
    now=None,
    weights=None,
    half_life=DEFAULT_HALF_LIFE_SECONDS,
) -> float:
    """Return one 0.0 - 1.0 score for a memory.

    Without a query the similarity term has nothing to say, so its
    weight is redistributed across the remaining signals rather than
    dragging every score toward zero.
    """

    resolved = resolve_weights(weights)

    query_vector = (
        embeddings.embed(query)
        if query is not None
        else {}
    )

    parts = {
        "importance": importance_score(memory),
        "recency": recency_score(memory, now, half_life),
    }

    if query_vector:
        parts["similarity"] = similarity_score(
            memory,
            query_vector,
        )

    total_weight = sum(
        resolved[key] for key in parts
    )

    if not total_weight:
        return 0.0

    return sum(
        resolved[key] * value
        for key, value in parts.items()
    ) / total_weight


def rank(
    memories,
    query=None,
    now=None,
    weights=None,
    half_life=DEFAULT_HALF_LIFE_SECONDS,
    limit=None,
) -> list:
    """Return (memory, score) pairs, best first.

    Ties break on memory id so the order is stable across runs.
    """

    if limit is not None:
        if isinstance(limit, bool) or not isinstance(limit, int):
            raise ValueError(
                "limit must be an integer or None."
            )

        if limit < 0:
            raise ValueError(
                "limit cannot be negative."
            )

    # Embed the query once instead of once per memory.
    query_vector = (
        embeddings.embed(query)
        if query is not None
        else {}
    )

    # Read the clock once. Left as None, every memory would be scored at a
    # slightly later instant, and memories made within a fraction of a
    # millisecond of each other could swap places (a GC pause mid-loop was
    # enough), breaking the "stable order" promise above.
    if now is None:
        now = datetime.now(timezone.utc)

    resolved = resolve_weights(weights)

    scored = []

    for memory in memories:
        parts = {
            "importance": importance_score(memory),
            "recency": recency_score(memory, now, half_life),
        }

        if query_vector:
            parts["similarity"] = similarity_score(
                memory,
                query_vector,
            )

        total_weight = sum(resolved[key] for key in parts)

        value = (
            sum(
                resolved[key] * part
                for key, part in parts.items()
            )
            / total_weight
            if total_weight
            else 0.0
        )

        scored.append((memory, value))

    scored.sort(
        key=lambda pair: (-pair[1], pair[0].id)
    )

    if limit is None:
        return scored

    return scored[:limit]


def select_context(
    memories,
    query=None,
    budget=DEFAULT_CONTEXT_BUDGET,
    now=None,
    weights=None,
    min_score=0.0,
) -> list:
    """Pick the best memories that fit inside a character budget.

    Greedy by rank: take the highest scoring memory that still fits
    and keep going, so one long memory cannot crowd out several short
    useful ones.
    """

    if isinstance(budget, bool) or not isinstance(budget, int):
        raise ValueError(
            "budget must be an integer."
        )

    if budget < 0:
        raise ValueError(
            "budget cannot be negative."
        )

    chosen = []
    used = 0

    for memory, value in rank(
        memories,
        query=query,
        now=now,
        weights=weights,
    ):
        if value < min_score:
            continue

        cost = len(str(memory.value))

        if used + cost > budget:
            continue

        chosen.append(memory)

        used += cost

    return chosen
