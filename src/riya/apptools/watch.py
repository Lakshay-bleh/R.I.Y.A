"""The background look-out: every few minutes check whether anything was installed (a cheap folder-time check first), and learn it."""

from __future__ import annotations

import threading

from riya.apptools import learn


class AppWatcher:
    def __init__(self, announce=None, interval: float = 300.0, first_delay: float = 90.0, scan=None, wait=None):
        self.announce = announce
        self.interval = interval
        self.first_delay = first_delay
        self._scan = scan or learn.scan
        self._stop = threading.Event()
        self._wait = wait or self._stop.wait
        self._thread: threading.Thread | None = None
        self.last: dict = {}

    def tick(self) -> dict:
        try:
            self.last = self._scan(announce=self.announce)

        except Exception as error:  # a look-out must never take the assistant down
            self.last = {"error": f"{type(error).__name__}: {error}"}

        return self.last

    def _loop(self) -> None:
        if self._wait(self.first_delay):
            return

        while not self._stop.is_set():
            self.tick()

            if self._wait(self.interval):
                return

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, daemon=True, name="riya-app-watch")
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
