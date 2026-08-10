# Turning memories into vectors so they can be compared.
#
# The default embedder is deliberately boring: it counts tokens and
# normalises the result, which gives lexical similarity with no model,
# no download and no network. That keeps RIYA importable everywhere.
#
# It is not a neural embedding, so it matches on shared words rather
# than shared meaning: "car" and "automobile" score zero against each
# other. When a real model is available, register it once with
# set_embedder() and every caller upgrades:
#
#     from riya.memory import embeddings
#     embeddings.set_embedder(my_model.encode)
#
# An embedder takes text and returns either a {token: weight} mapping
# or a sequence of floats. Both compare correctly under cosine().

import math
import re


TOKEN_PATTERN = re.compile(r"[a-z0-9]+")

# Words carrying so little signal that matching on them is noise.
STOP_WORDS = frozenset(
    {
        "a",
        "am",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "for",
        "from",
        "i",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "was",
        "with",
    }
)


def tokenize(text) -> list:
    """Split any value into comparable lowercase tokens."""

    if text is None:
        return []

    words = TOKEN_PATTERN.findall(str(text).lower())

    kept = [
        word
        for word in words
        if word not in STOP_WORDS
    ]

    # A text made only of stop words still deserves to be comparable.
    return kept or words


def default_embed(text) -> dict:
    """Return an L2-normalised term-frequency vector."""

    counts = {}

    for token in tokenize(text):
        counts[token] = counts.get(token, 0.0) + 1.0

    return normalize(counts)


_embedder = default_embed


def set_embedder(embedder):
    """Install the function used to embed text. None restores default."""

    global _embedder

    if embedder is None:
        _embedder = default_embed

        return _embedder

    if not callable(embedder):
        raise ValueError(
            "An embedder must be callable."
        )

    _embedder = embedder

    return _embedder


def get_embedder():
    """Return the embedder currently in use."""

    return _embedder


def embed(text) -> dict:
    """Embed text with whichever embedder is installed."""

    return as_vector(_embedder(text))


def as_vector(raw) -> dict:
    """Accept a mapping or a sequence of floats, return a mapping."""

    if isinstance(raw, dict):
        return raw

    try:
        return {
            index: float(weight)
            for index, weight in enumerate(raw)
        }

    except TypeError:
        raise ValueError(
            "An embedder must return a mapping or a sequence of numbers."
        )


def magnitude(vector: dict) -> float:
    """Return the Euclidean length of a vector."""

    return math.sqrt(
        sum(weight * weight for weight in vector.values())
    )


def normalize(vector: dict) -> dict:
    """Scale a vector to unit length. A zero vector stays empty."""

    length = magnitude(vector)

    if not length:
        return {}

    return {
        token: weight / length
        for token, weight in vector.items()
    }


def cosine(left: dict, right: dict) -> float:
    """Return cosine similarity between two vectors, in 0.0 - 1.0.

    Both sides are normalised first, so callers do not have to care
    whether an embedder returns unit vectors.
    """

    if not left or not right:
        return 0.0

    left = normalize(left)
    right = normalize(right)

    # Walk the smaller side; missing tokens contribute nothing.
    if len(right) < len(left):
        left, right = right, left

    total = sum(
        weight * right.get(token, 0.0)
        for token, weight in left.items()
    )

    # Floating point can drift a hair outside the valid range.
    return max(0.0, min(1.0, total))


def similarity(left, right) -> float:
    """Return how alike two pieces of text are, in 0.0 - 1.0."""

    return cosine(embed(left), embed(right))
