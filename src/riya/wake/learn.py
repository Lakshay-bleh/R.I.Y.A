"""What RIYA learns: facts the user tells it, and facts it found on the web.

"remember that my favourite colour is blue", "my name is Lakshay", "I like cricket" are saved;
"what do you know about me" lists them; "forget my favourite colour" removes them. Before an
answer, the facts that matter to the question are recalled (local embeddings when Ollama has
one, word overlap otherwise) and handed to the model.

Facts live in RIYA's memory store with a tag: "user" for what the user said, "web" for what a
search found (with its source and date).
"""

from __future__ import annotations

import datetime
import re

from riya.wake.intents import Intent

USER, WEB = "user", "web"
RELEVANT = 0.55
WEB_RELEVANT = 0.75
_SWAPS = [(r"\bmy\b", "your"), (r"\bmine\b", "yours"), (r"\bi am\b", "you are"), (r"\bi'm\b", "you're"), (r"\bi\b", "you"), (r"\bme\b", "you"),
          (r"\bmyself\b", "yourself"), (r"\bi've\b", "you've"), (r"\bam\b", "are")]


def second_person(text: str) -> str:
    """"my favourite colour is blue" -> "your favourite colour is blue" (for saying it back)."""

    out = text

    for pattern, word in _SWAPS:
        out = re.sub(pattern, word, out, flags=re.I)

    return out


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().rstrip(".!?")).strip()


class Memories:
    """The user's facts and the web's facts in RIYA's memory store."""

    def __init__(self, manager=None, embedder=None, today=datetime.date.today):
        self._manager = manager
        self._embedder = embedder
        self.today = today

    @property
    def manager(self):
        if self._manager is None:
            # the agent's own store, so both see (and save) the same facts
            from riya.ai.api import get_memory_integration

            self._manager = get_memory_integration().manager

        return self._manager

    def _embedder_or_none(self):
        if self._embedder is None:
            try:
                from riya.local.embeddings import default_embedder

                self._embedder = default_embedder() or False

            except Exception:
                self._embedder = False

        return self._embedder or None

    def _with_tag(self, tag: str) -> list:
        return [m for m in self.manager.list() if tag in (m.tags or [])]

    # -- saving and removing ------------------------------------------------------

    def remember(self, fact: str, source: str = "", site: str = "", question: str = "") -> object:
        fact = _clean(fact)
        tag = WEB if source else USER

        for old in self._with_tag(tag):
            if str(old.value).lower() == fact.lower():
                return old  # already known

        metadata = {"date": self.today().isoformat()}

        if source:
            metadata.update(source=source, site=site, question=question)

        return self.manager.remember(fact, importance=3 if tag == USER else 2, tags=[tag, "fact"], metadata=metadata)

    def about_me(self) -> list[str]:
        return [str(m.value) for m in sorted(self._with_tag(USER), key=lambda m: m.created_at)]

    def forget(self, what: str) -> list[str]:
        """Remove the user's facts that match what; "everything" removes them all. Returns what was removed."""

        facts = self._with_tag(USER)
        what = _clean(what)

        if re.fullmatch(r"(?:everything|all|it all|all of it)(?: (?:about me|you know|you know about me))?", what.lower()):
            chosen = facts
        else:
            scores = self._scores(what, [str(m.value) for m in facts])
            best = max(scores, default=0.0)
            chosen = [m for m, s in zip(facts, scores) if s >= max(RELEVANT, best - 0.05)] if best >= RELEVANT else []

        for memory in chosen:
            self.manager.delete(memory.id)

        return [str(m.value) for m in chosen]

    # -- recalling ----------------------------------------------------------------------

    def _scores(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []

        from riya.local.embeddings import cosine_dense, tfidf_scores

        words = tfidf_scores(query, texts)
        dense = [0.0] * len(texts)
        embedder = self._embedder_or_none()

        if embedder is not None:
            try:
                vectors = embedder.embed([query] + texts)
                dense = [cosine_dense(vectors[0], v) for v in vectors[1:]]

            except Exception:
                pass

        # shared words count for a lot ("favourite colour"); meaning alone has to be close
        return [max(d, (w + 0.4) if w > 0.15 else 0.0) for d, w in zip(dense, words)]

    def recall(self, question: str, limit: int = 3) -> list[str]:
        """Facts worth knowing before answering question (user facts and dated web facts)."""

        memories = self._with_tag(USER) + self._with_tag(WEB)
        scores = self._scores(question, [str(m.value) for m in memories])
        # a web fact must be about the same thing (it is long and shares words like "India" with many questions)
        ranked = sorted(((score, self.describe(m)) for score, m in zip(scores, memories)
                         if score >= (WEB_RELEVANT if WEB in (m.tags or []) else RELEVANT)), key=lambda pair: -pair[0])

        return [text for _, text in ranked[:limit]]

    ASK_MINE = re.compile(r"^\s*(?:what|who|where|which|when)(?:'s| is| are| was| were)\s+my\s+([\w' -]{2,40}?)\s*\??\s*$", re.I)

    def direct_answer(self, question: str) -> str | None:
        """ "What is my favourite colour?" answered straight from what the user said ("Your favourite colour is blue."),
        with no model in between: exact, instant, and it cannot ramble."""

        asked = self.ASK_MINE.match(question or "")

        if not asked:
            return None

        thing = _clean(asked.group(1))

        for memory in reversed(self._with_tag(USER)):  # the newest statement wins
            said = str(memory.value)
            found = re.match(rf"^\s*(?:the user'?s|my|your)\s+{re.escape(thing)}\s+(?:is|are|was)\s+(.+?)\.?\s*$", said, re.I)

            if found:
                return f"Your {thing} is {found.group(1).strip()}."

        return None

    @staticmethod
    def describe(memory) -> str:
        if WEB in (memory.tags or []):
            meta = memory.metadata or {}

            return f"{memory.value} (found on {meta.get('site') or 'the web'}, {meta.get('date', '')})".replace(", )", ")")

        return f"The user told you: {memory.value}"


# ------------------------------------------------------------------------------- spoken commands

REMEMBER = re.compile(r"^(?:please |can you |could you )?(?:remember|note|keep in mind|don't forget)(?: that| this)?[:,]? (.+)$", re.I)
NAME = re.compile(r"^(?:my name is|my name's|call me|you can call me) ([a-z][\w .'-]{0,40})$", re.I)
LIKES = re.compile(r"^i (?:really |also )?(like|love|enjoy|prefer|hate|dislike|don't like|do not like|am allergic to|support) (.+)$", re.I)
MY_FACT = re.compile(r"^my ([\w' ]{2,40}?) (?:is|are|was) (.+)$", re.I)
ABOUT_ME = re.compile(r"^(?:what|tell me what|what all|what else) (?:do you|did you|have you) (?:know|remember|learn(?:ed|t)?) about me$|"
                      r"^what do you remember$|^what have you learn(?:ed|t)$|^who am i$", re.I)
FORGET = re.compile(r"^(?:please )?(?:forget|stop remembering|delete the memory|remove the memory)(?: that| about)? (.+)$", re.I)


def _said(text: str) -> str:
    return _clean(re.sub(r"^(?:hey |ok |okay )?(?:riya|ria|rhea)[ ,]+", "", text.strip(), flags=re.I))


def learn_intent(text: str, memories: Memories) -> Intent | None:
    """A remember / what-do-you-know / forget request, or None."""

    said = _said(text)

    if (m := REMEMBER.match(said)) and len(m.group(1).split()) >= 2:
        fact = m.group(1)

        def remember():
            memories.remember(fact)

            return f"Okay, I'll remember that {second_person(fact)}."

        return Intent("remember", remember, False, said)

    if m := NAME.match(said):
        name = m.group(1).strip().title()

        def name_it():
            memories.remember(f"My name is {name}")

            return f"Nice to meet you, {name}! I'll remember that."

        return Intent("remember", name_it, False, said)

    if (m := LIKES.match(said)) and not said.endswith("?"):
        def likes():
            memories.remember(said)

            return f"Got it, {second_person(said)}. I'll remember that."

        return Intent("remember", likes, False, said)

    if (m := MY_FACT.match(said)) and not said.endswith("?") and not re.match(r"^my (?:battery|volume|screen|wifi|computer|laptop)\b", said, re.I):
        def fact():
            memories.remember(said)

            return f"Okay, I'll remember that {second_person(said)}."

        return Intent("remember", fact, False, said)

    if ABOUT_ME.match(said):
        def about():
            facts = memories.about_me()

            if not facts:
                return "I don't know anything about you yet. Tell me something, like: remember that my favourite colour is blue."

            return "Here's what I know about you: " + "; ".join(second_person(f) for f in facts[-12:]) + "."

        return Intent("memories", about, False, said)

    if m := FORGET.match(said):
        what = m.group(1)

        def forget():
            gone = memories.forget(what)

            if not gone:
                return f"I couldn't find anything about {second_person(what)} to forget."

            return "Done, I've forgotten everything I knew about you." if len(gone) > 1 and re.match(r"(?:everything|all)", what, re.I) \
                else f"Okay, I've forgotten that {second_person(gone[0])}." if len(gone) == 1 else f"Okay, I've forgotten {len(gone)} things."

        return Intent("forget", forget, True, said)

    return None


__all__ = ["Memories", "learn_intent", "second_person"]
