"""Pick the few tools that matter for a goal (small models drown in 60)."""

from __future__ import annotations

from riya.local.embeddings import rank_texts, words

# Memory tools and the os.run escape hatch are always offered: when no specific
# tool matches, a small model still has a way to act.
ALWAYS = ("riya.recall", "riya.remember", "os.run", "forge.create_tool")


def shortlist(goal: str, tools: list, n: int = 12, embedder=None, always=ALWAYS) -> list:
    """Top-n tools by similarity to the goal, plus keyword matches, plus a few always-on ones."""

    if len(tools) <= n:
        return list(tools)

    docs = [f"{t.name.replace('.', ' ').replace('_', ' ')}. {t.description}" for t in tools]
    scores = rank_texts(goal, docs, embedder)
    goal_words = set(words(goal))

    def blended(i: int) -> float:
        text_words = set(words(docs[i]))
        overlap = len(goal_words & text_words) / (len(goal_words) or 1)

        return scores[i] + 0.5 * overlap

    ranked = sorted(range(len(tools)), key=blended, reverse=True)
    chosen = [i for i in ranked if tools[i].name not in always][: max(1, n - len(always))]
    chosen += [i for i, t in enumerate(tools) if t.name in always]
    chosen.sort(key=ranked.index)

    return [tools[i] for i in chosen]
