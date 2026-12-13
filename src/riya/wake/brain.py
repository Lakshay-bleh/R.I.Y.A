"""Answers that think: recall what RIYA knows, go to the internet when the question needs it,
and stream the answer as it is written.

    question -> recall facts -> fresh/factual? -> web: search, read the top pages, answer from them
                                              -> no:  the small model answers; if it says it does not
                                                      know, the web is tried before anything is said

Brain.answer() yields events the popup turns into what you see and hear:
    ("step", "Searching the web")   ("text", "Narendra ")   ("sources", ["wikipedia.org", ...])
"""

from __future__ import annotations

import datetime
import re

from riya.wake.chat import SYSTEM, tidy_answer
from riya.wake.language import is_english, name, reply_rule

# Questions whose answer changes, or that a small model would only guess at.
FRESH = re.compile(
    r"\b(?:news|headlines?|latest|newest|today|today's|todays|tonight|yesterday|tomorrow|this (?:week|month|year)|right now|currently|"
    r"at the moment|these days|recent(?:ly)?|score|scores|who won|won the|winner|result of|results of|price of|prices? of|cost of|"
    r"how much (?:is|does|are)|stock|share price|exchange rate|rate of|in (?:rupees|dollars|inr|usd)|election|elected|match|"
    r"release date|released|launch(?:ed)?|update on|weather (?:tomorrow|this week|forecast)|forecast|traffic|"
    r"(?:current|present|new) (?:president|prime minister|ceo|captain|chief minister|governor|leader|champion|owner)|"
    r"who is the (?:president|prime minister|pm|ceo|captain|chief minister|cm|governor|owner|chairman|head|leader|founder|richest)|"
    r"population of|net worth|search (?:the web |online |the internet )?for|look up|find out|google|on the internet|online)\b",
    re.I)
RECENT_YEAR = re.compile(r"\b20(?:2[4-9]|[3-9]\d)\b")
DONT_KNOW = re.compile(
    r"^\s*SEARCH\b|\b(?:i don't know|i do not know|i'm not sure|i am not sure|not sure|i don't have (?:access|real[- ]time|current|up[- ]to[- ]date|information)|"
    r"i do not have (?:access|real[- ]time|current|up[- ]to[- ]date|information)|i (?:cannot|can't|am unable to|'m unable to) (?:browse|access|check|look up|provide real)|"
    r"as of my (?:last|knowledge)|knowledge cut-?off|real[- ]time (?:data|information)|i don't have the latest|check (?:a|an|the) (?:reliable|official|news))",
    re.I)
SENTENCE_END = re.compile(r"[.!?।]\s|[.!?।]$")
WEB_SYSTEM = ("You are Riya, a friendly voice assistant. Today is {today}. Answer the question using only the web results below "
              "(prefer the most recent ones). One or two short spoken sentences, plain words, no lists, no markdown, no links, "
              "do not mention the sources by name. Never give a number, name or date that is not in the results; if they do not answer it, say you could not find it.")


def today_words(today: datetime.date) -> str:
    return today.strftime("%A %d %B %Y")


def needs_web(question: str) -> bool:
    """Cheap routing: words that mean the answer is fresh or must be looked up."""

    return bool(FRESH.search(question or "") or RECENT_YEAR.search(question or ""))


def chat_messages(question: str, facts=(), language: str = "en", today: datetime.date | None = None, context: str = "") -> list[dict]:
    system = SYSTEM + f" Today is {today_words(today or datetime.date.today())}."

    if context:
        system += (" Earlier in this conversation: " + context + ". Use it to resolve references like 'it', 'that', 'the same', 'again', "
                   "and to answer questions about what was just said or asked.")

    if facts:
        system += " Things you know (use one only if the question is about it): " + " ".join(f"- {f}" for f in facts)

    system += " If the question needs current information you do not have, reply with only the word SEARCH."

    if not is_english(language):
        system += " " + reply_rule(language)

    return [{"role": "system", "content": system}, {"role": "user", "content": question}]


class Brain:
    def __init__(self, chat, memories=None, web=None, today=datetime.date.today, read_timeout: float = 5.0, readers: int = 3, localize=None):
        self.chat = chat            # QuickChat: stream(messages) -> pieces
        self.memories = memories    # riya.wake.learn.Memories (or None)
        self._web = web             # riya.web (a fake in tests)
        self.today = today
        self.read_timeout = read_timeout
        self.readers = readers
        self.localize = localize or (lambda text, language: text)  # fixed English messages into the user's language

    @property
    def web(self):
        if self._web is None:
            from riya import web

            self._web = web

        return self._web

    def recall(self, question: str) -> list[str]:
        if self.memories is None:
            return []

        try:
            return self.memories.recall(question)

        except Exception:
            return []

    # -- the answer ----------------------------------------------------------------------

    def answer(self, question: str, language: str = "en", heard: str = "", context: str = ""):
        """Events for one answer. `question` is in English; `language` is the language to answer in."""

        facts = self.recall(question)

        if needs_web(question):
            yield from self.from_web(question, language, facts)

            return

        pieces = self.chat.stream(chat_messages(heard or question, facts, language, self.today(), context))
        held = ""

        for piece in pieces:
            held += piece

            # hold the first sentence back: "I don't know" must turn into a search, not be said
            if SENTENCE_END.search(held) or len(held) > 120:
                break

        if DONT_KNOW.search(held):
            _close(pieces)

            yield from self.from_web(question, language, facts)

            return

        yield "text", held

        for piece in pieces:
            yield "text", piece

    def from_web(self, question: str, language: str = "en", facts=()):
        yield "step", "Searching the web"

        try:
            results = self.web.search(question)

        except Exception as error:
            message = str(error) if isinstance(error, self.web.WebError) else "I couldn't reach the internet just now."

            yield "text", message if is_english(language) else self.localize(message, language)

            return

        pages = self._read(results)
        sites = []

        for item in pages + [r for r in results if r.engine == "news"]:
            site = item["site"] if isinstance(item, dict) else item.site

            if site and site not in sites:
                sites.append(site)

        yield "sources", sites[:3]

        context = self._context(results, pages)
        system = WEB_SYSTEM.format(today=today_words(self.today()))

        if facts:
            system += " Also known: " + " ".join(facts)

        if not is_english(language):
            system += " " + reply_rule(language)

        said = ""

        for piece in self.chat.stream([{"role": "system", "content": system},
                                       {"role": "user", "content": f"Web results:\n{context}\n\nQuestion: {question}"}], max_tokens=180):
            said += piece

            yield "text", piece

        self._learn(question, tidy_answer(said), pages, results)

    def _read(self, results) -> list[dict]:
        """Readable text of the top pages, read at the same time (news links are redirects: their headlines are enough)."""

        from concurrent.futures import ThreadPoolExecutor, wait

        wanted = [r for r in results if r.engine != "news"][: self.readers]

        if not wanted:
            return []

        pool = ThreadPoolExecutor(len(wanted))
        futures = [pool.submit(self.web.read, r.url, 1800) for r in wanted]
        done, _ = wait(futures, timeout=self.read_timeout)
        pool.shutdown(wait=False, cancel_futures=True)
        pages = []

        for future in futures:
            if future in done and future.exception() is None and (future.result() or {}).get("text"):
                pages.append(future.result())

        return pages

    @staticmethod
    def _context(results, pages) -> str:
        lines = [f"[{p['site']}] {p.get('title', '')}: {p['text'][:1500]}" for p in pages]
        read = {p["url"] for p in pages}

        for r in results:
            if r.url not in read and (r.snippet or r.title):
                lines.append(f"[{r.site}] {r.title}: {r.snippet[:300]}")

        return "\n\n".join(lines)[:6000]

    def _learn(self, question: str, answer: str, pages, results) -> None:
        """A useful answer is kept, with where it came from and when."""

        if self.memories is None or not answer or DONT_KNOW.search(answer) or re.search(r"could(?: ?n't| not) find", answer, re.I):
            return

        source = (pages[0]["url"] if pages else (results[0].url if results else ""))
        site = (pages[0]["site"] if pages else (results[0].site if results else ""))

        try:
            self.memories.remember(f"{question.rstrip('?')}: {answer}", source=source or "web", site=site, question=question)

        except Exception:
            pass


def _close(generator) -> None:
    try:
        generator.close()

    except Exception:
        pass


__all__ = ["Brain", "chat_messages", "needs_web", "name"]
