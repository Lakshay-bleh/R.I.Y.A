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

    def trim(self, prompt: str) -> str:
        if not prompt:
            return prompt

        if count_tokens(prompt) <= self.max_tokens:
            return prompt

        return truncate(prompt, self.max_tokens)


__all__ = ["ContextManager"]
