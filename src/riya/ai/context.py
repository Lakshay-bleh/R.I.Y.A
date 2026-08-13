from __future__ import annotations

from typing import List, Dict

from riya.ai.tokenizer import count_tokens, truncate


class ContextManager:
    def __init__(self, max_tokens: int = 2048):
        self.max_tokens = max_tokens
        self._conversations: Dict[str, List[str]] = {}

    def add_message(self, conv_id: str, message: str) -> None:
        self._conversations.setdefault(conv_id, []).append(message)
        self._prune(conv_id)

    def get_context(self, conv_id: str) -> List[str]:
        return list(self._conversations.get(conv_id, []))

    def clear(self, conv_id: str) -> None:
        self._conversations.pop(conv_id, None)

    def _prune(self, conv_id: str) -> None:
        msgs = self._conversations.get(conv_id, [])
        total_tokens = sum(count_tokens(m) for m in msgs)
        while total_tokens > self.max_tokens and msgs:
            removed = msgs.pop(0)
            total_tokens -= count_tokens(removed)

    def trim_messages(self, messages: List[Dict]) -> List[Dict]:
        """Drop the oldest non-system turns until messages fit the budget.

        System messages are never dropped: they carry instructions and
        recalled memory, and are usually short relative to a long
        conversation history.
        """

        system = [m for m in messages if m.get("role") == "system"]
        turns = [m for m in messages if m.get("role") != "system"]

        def total_tokens(items):
            return sum(count_tokens(item.get("content", "")) for item in items)

        while turns and total_tokens(system) + total_tokens(turns) > self.max_tokens:
            turns.pop(0)

        return system + turns

    def trim(self, prompt: str) -> str:
        if not prompt:
            return prompt

        if count_tokens(prompt) <= self.max_tokens:
            return prompt

        return truncate(prompt, self.max_tokens)


__all__ = ["ContextManager"]
