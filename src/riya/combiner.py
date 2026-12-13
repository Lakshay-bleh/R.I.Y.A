"""The third unit: folds a spoken extra note into the running task, and keeps a short rolling summary.

While a task runs, one unit does the work, one listens (barge-in), and this one combines: it takes the
current goal, a rolling summary of what has been done so far and the new note, and writes one updated
instruction for the running agent to continue with. The summary stays small (older steps are squeezed
into a line) so the same context can be reused on the next turn without growing.

Everything has a plain fallback, so a slow or missing model never loses a note.
"""

from __future__ import annotations

import re

KEEP = 6          # recent steps kept word for word
LINE = 140        # characters per remembered step
SUMMARY_LIMIT = 700


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)).strip()


class RollingSummary:
    """The last few steps in full, everything older squeezed into one short line."""

    def __init__(self, compress=None, keep: int = KEEP):
        self.compress = compress  # compress(text) -> shorter text (a small model); None = just trim
        self.keep = keep
        self.older = ""
        self.lines: list[str] = []

    def add(self, line: str) -> None:
        line = _clean(line)[:LINE]

        if not line:
            return

        self.lines.append(line)

        if len(self.lines) > self.keep * 2:
            self._fold()

    def mark_failed(self) -> None:
        if self.lines and not self.lines[-1].endswith("(failed)"):
            self.lines[-1] += " (failed)"

    def _fold(self) -> None:
        old, self.lines = self.lines[:-self.keep], self.lines[-self.keep:]
        text = (self.older + "; " if self.older else "") + "; ".join(old)

        try:
            squeezed = _clean(self.compress(text)) if self.compress else ""

        except Exception:
            squeezed = ""

        self.older = (squeezed or text)[:SUMMARY_LIMIT // 2]
        # a trimmed fallback keeps the tail, which is the newest

        if not squeezed and len(text) > SUMMARY_LIMIT // 2:
            self.older = "..." + text[-(SUMMARY_LIMIT // 2 - 3):]

    def text(self, limit: int = SUMMARY_LIMIT) -> str:
        parts = ([f"Earlier: {self.older}"] if self.older else []) + self.lines

        return "; ".join(parts)[-limit:]

    def clear(self) -> None:
        self.older, self.lines = "", []

    def __bool__(self) -> bool:
        return bool(self.older or self.lines)


MERGE_PROMPT = (
    "A voice assistant is in the middle of a task.\n"
    "Task: {goal}\nDone so far: {summary}\nThe user just added: \"{note}\"\n"
    "Write ONE updated instruction (one or two short sentences) for the assistant to continue with: keep the original task, "
    "include the new note, and do not redo what is already done. Reply with the instruction only."
)
SQUEEZE_PROMPT = "Squeeze these finished steps into one short line (max 25 words), keeping names and results:\n{text}"


def merge_fallback(goal: str, summary: str, note: str) -> str:
    done = f" Already done (do not repeat): {summary}." if summary else ""

    return f"{goal.strip().rstrip('.')}. Also: {note.strip()}.{done}"


class Combiner:
    """merge() and squeeze() with a small local model, falling back to plain text if it is slow or missing."""

    def __init__(self, client=None, timeout: float = 40.0):
        self._client = client
        self.timeout = timeout
        self._model: str | None = None

    @property
    def client(self):
        if self._client is None:
            from riya.local.ollama import OllamaClient

            self._client = OllamaClient(timeout=self.timeout)

        return self._client

    def model(self) -> str | None:
        if self._model is None:
            from riya.local.router import pick_name

            self._model = pick_name("instant", self.client.models()) or ""

        return self._model or None

    def _ask(self, prompt: str, tokens: int) -> str:
        model = self.model()

        if not model:
            return ""

        reply = self.client.chat(model, [{"role": "user", "content": prompt}], options={"num_predict": tokens, "temperature": 0.2},
                                 keep_alive="10m")

        return _clean((reply.get("message") or {}).get("content") or "").strip('"')

    def merge(self, goal: str, summary: str, note: str) -> str:
        try:
            text = self._ask(MERGE_PROMPT.format(goal=goal[:300], summary=summary[-500:] or "nothing yet", note=note[:200]), 120)

            keywords = [w for w in re.findall(r"[a-z0-9']+", note.lower()) if len(w) > 3] or note.lower().split()

            if len(text) >= 12 and any(w in text.lower() for w in keywords):  # the note must actually be in the new instruction
                return text

        except Exception:
            pass

        return merge_fallback(goal, summary, note)

    def squeeze(self, text: str) -> str:
        try:
            return self._ask(SQUEEZE_PROMPT.format(text=text[-900:]), 60)

        except Exception:
            return ""
