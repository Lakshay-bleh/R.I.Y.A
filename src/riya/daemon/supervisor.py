"""Keeps installed MCP servers running: start at boot, ping, restart when they die."""

from __future__ import annotations

import threading

from riya.connect.store import ConnectionStore


class McpSupervisor:
    def __init__(self, manager, store: ConnectionStore | None = None, interval: float = 30.0):
        self.manager = manager
        self.store = store or ConnectionStore()
        self.interval = interval
        self._stop = threading.Event()
        self.started: list[str] = []

    def names(self) -> list[str]:
        return [n for n, e in self.store.load().items() if e.get("kind") == "mcp" and e.get("autostart")]

    def start_all(self) -> None:
        for name in self.names():
            try:
                entry = self.store.get(name)
                self.manager._mcp_client(name, entry)
                self.started.append(name)

            except Exception as error:
                self.manager.errors[name] = str(error)

    def sweep(self) -> dict[str, bool]:
        """One health pass; returns {name: healthy}."""

        result = {}

        for name in self.names():
            result[name] = self.manager.check(name)

        return result

    def run(self) -> None:
        def loop():
            self.start_all()

            while not self._stop.wait(self.interval):
                try:
                    self.sweep()
                except Exception:
                    pass

        threading.Thread(target=loop, daemon=True, name="riya-mcp-supervisor").start()

    def stop(self) -> None:
        self._stop.set()
