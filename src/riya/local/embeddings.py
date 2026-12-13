"""Text similarity with no cloud: Ollama embeddings, else pure-python TF-IDF."""

from __future__ import annotations

import math
import re
from collections import Counter

from riya.local.ollama import OllamaClient, OllamaError

_WORD = re.compile(r"[a-z0-9_]+")
_STOP = {"the", "a", "an", "and", "or", "of", "to", "in", "is", "it", "for", "on", "my", "me", "what", "how",
         "do", "does", "i", "you", "with", "this", "that", "be", "are", "was", "at", "by", "from", "as"}


def words(text: str) -> list[str]:
    found = _WORD.findall(text.lower().replace("_", " ").replace(".", " "))

    return [w for w in found if w not in _STOP] or found


class OllamaEmbedder:
    """Dense vectors from a local Ollama embedding model."""

    def __init__(self, client: OllamaClient | None = None, model: str | None = None, batch: int = 32):
        self.client = client or OllamaClient()
        self._model = model
        self.batch = batch

    @property
    def model(self) -> str:
        if not self._model:
            self._model = self._pick()

        return self._model

    @model.setter
    def model(self, value: str) -> None:
        self._model = value

    def _pick(self) -> str:
        from riya.local.router import choose, installed_models, recommend

        pick = choose("embed", installed_models(self.client))

        return pick.name or pick.pull or (recommend("embed").name if recommend("embed") else "")

    def available(self) -> bool:
        return self.client.running() and self.client.has(self.model)

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []

        for start in range(0, len(texts), self.batch):
            out.extend(self.client.embed(self.model, texts[start:start + self.batch]))

        return out


def cosine_dense(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))

    return dot / (na * nb) if na and nb else 0.0


def tfidf_scores(query: str, texts: list[str]) -> list[float]:
    """Cosine similarity of the query to each text under TF-IDF weights."""

    docs = [Counter(words(t)) for t in texts]
    n = len(docs) or 1
    df: Counter = Counter()

    for doc in docs:
        df.update(doc.keys())

    def weigh(counts: Counter) -> dict:
        return {w: (1 + math.log(c)) * (math.log((n + 1) / (df.get(w, 0) + 1)) + 1) for w, c in counts.items()}

    q = weigh(Counter(words(query)))
    qn = math.sqrt(sum(v * v for v in q.values()))
    scores = []

    for doc in docs:
        d = weigh(doc)
        dn = math.sqrt(sum(v * v for v in d.values()))
        dot = sum(v * d.get(w, 0.0) for w, v in q.items())
        scores.append(dot / (qn * dn) if qn and dn else 0.0)

    return scores


def rank_texts(query: str, texts: list[str], embedder: OllamaEmbedder | None = None) -> list[float]:
    """Similarity of each text to the query. Dense if an embedder works,
    TF-IDF otherwise (never fails because a model is missing)."""

    if embedder is not None:
        try:
            vectors = embedder.embed([query] + texts)

            return [cosine_dense(vectors[0], v) for v in vectors[1:]]

        except (OllamaError, KeyError, IndexError):
            pass

    return tfidf_scores(query, texts)


def default_embedder() -> OllamaEmbedder | None:
    embedder = OllamaEmbedder()

    return embedder if embedder.available() else None


def install_memory_embedder(embedder: OllamaEmbedder | None = None) -> bool:
    """Make the memory subsystem use local neural embeddings when available."""

    embedder = embedder or default_embedder()

    if embedder is None:
        return False

    from riya.memory import embeddings

    cache: dict[str, list[float]] = {}

    def embed(text):
        key = str(text)

        if key not in cache:
            try:
                cache[key] = embedder.embed([key])[0]

            except (OllamaError, KeyError, IndexError):
                return embeddings.default_embed(text)

        return cache[key]

    embeddings.set_embedder(embed)

    return True
