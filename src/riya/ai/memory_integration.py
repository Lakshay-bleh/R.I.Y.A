from __future__ import annotations

from typing import List

from riya.memory.manager import MemoryManager
from riya.memory.models import MemoryType


class MemoryIntegration:
    def __init__(
        self,
        manager: MemoryManager | None = None,
        memory_type: MemoryType | str = MemoryType.FACT,
    ):
        self.manager = manager or MemoryManager()
        self.memory_type = MemoryType.coerce(memory_type)

    def remember(self, value: str, importance: int = 1, tags: list[str] | None = None):
        return self.manager.remember(
            value,
            memory_type=self.memory_type,
            importance=importance,
            tags=tags,
        )

    def recall(self, query: str, limit: int = 5) -> List[str]:
        memories = self.manager.similar(query, limit=limit * 3)
        # A run that did not finish teaches nothing, and its words misled the next run into repeating it.
        useful = [m for m in memories if not ("outcome" in (m.tags or []) and "did not finish" in str(m.value))]

        return [memory.value for memory in useful[:limit]]

    def clear(self) -> bool:
        return self.manager.clear()

    def list(self, memory_type=None) -> list:
        return self.manager.list(memory_type)


__all__ = ["MemoryIntegration"]
