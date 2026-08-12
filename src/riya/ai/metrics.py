from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Dict, List


class Metrics:
    def __init__(self):
        self.counters: Dict[str, int] = {}
        self.timings: Dict[str, List[float]] = {}

    def incr(self, key: str, amount: int = 1) -> None:
        self.counters[key] = self.counters.get(key, 0) + amount

    def get_counter(self, key: str) -> int:
        return self.counters.get(key, 0)

    @contextmanager
    def time(self, key: str):
        t0 = time.perf_counter()
        try:
            yield
        finally:
            elapsed = time.perf_counter() - t0
            self.timings.setdefault(key, []).append(elapsed)

    def get_timings(self, key: str):
        return list(self.timings.get(key, []))


DEFAULT_METRICS = Metrics()


__all__ = ["Metrics", "DEFAULT_METRICS"]