# The states a tool moves through, and the events it emits.
#
# A tool is REGISTERED when the registry accepts it, ENABLED or
# DISABLED as it is toggled, and REMOVED once it is gone. Removal is
# final: a removed tool is not re-enabled, it is registered again.
#
# Hooks exist so other parts of RIYA (audit logs, the CLI, a future
# agent) can watch tools appear and disappear without the registry
# needing to know they exist.

from enum import Enum


class ToolState(str, Enum):
    REGISTERED = "registered"
    ENABLED = "enabled"
    DISABLED = "disabled"
    REMOVED = "removed"


class ToolEvent(str, Enum):
    REGISTERED = "registered"
    ENABLED = "enabled"
    DISABLED = "disabled"
    REMOVED = "removed"
    EXECUTED = "executed"
    FAILED = "failed"


# Which transitions make sense. Removal is terminal.
ALLOWED_TRANSITIONS = {
    ToolState.REGISTERED: {
        ToolState.ENABLED,
        ToolState.DISABLED,
        ToolState.REMOVED,
    },
    ToolState.ENABLED: {
        ToolState.DISABLED,
        ToolState.REMOVED,
    },
    ToolState.DISABLED: {
        ToolState.ENABLED,
        ToolState.REMOVED,
    },
    ToolState.REMOVED: set(),
}


def can_transition(current, target) -> bool:
    """Return True if a tool may move from current to target."""

    current = ToolState(current)
    target = ToolState(target)

    return target in ALLOWED_TRANSITIONS[current]


class LifecycleError(RuntimeError):
    """Raised when a tool is asked to make an impossible move."""


class Lifecycle:
    """Tracks tool states and notifies listeners about changes.

    Listener failures are swallowed on purpose: a broken audit log
    should not stop a tool from being registered.
    """

    def __init__(self):
        self._states = {}
        self._listeners = {}
        self._history = []

    # ========================================================
    # STATE
    # ========================================================

    def state(self, name: str):
        """Return a tool's state, or None if it was never seen."""

        return self._states.get(name)

    def set_state(self, name: str, state, force: bool = False):
        """Move a tool to a new state, refusing impossible moves."""

        target = ToolState(state)

        current = self._states.get(name)

        if current is not None and not force:
            if not can_transition(current, target):
                raise LifecycleError(
                    f"Tool '{name}' cannot move from "
                    f"{current.value} to {target.value}."
                )

        self._states[name] = target

        return target

    def states(self) -> dict:
        """Return a copy of every tracked state."""

        return dict(self._states)

    def forget(self, name: str) -> bool:
        """Stop tracking a tool entirely."""

        return self._states.pop(name, None) is not None

    # ========================================================
    # LISTENERS
    # ========================================================

    def on(self, event, listener):
        """Register a listener for one lifecycle event."""

        if not callable(listener):
            raise ValueError(
                "Lifecycle listeners must be callable."
            )

        key = ToolEvent(event)

        self._listeners.setdefault(key, []).append(listener)

        return listener

    def off(self, event, listener) -> bool:
        """Remove a previously registered listener."""

        key = ToolEvent(event)

        listeners = self._listeners.get(key, [])

        if listener not in listeners:
            return False

        listeners.remove(listener)

        return True

    def emit(self, event, name: str, **details):
        """Tell every listener that something happened."""

        key = ToolEvent(event)

        record = {"event": key, "tool": name, **details}

        self._history.append(record)

        for listener in list(self._listeners.get(key, [])):
            try:
                listener(record)

            except Exception:
                # A listener that raises is a bug in the listener,
                # not a reason to fail the operation that triggered it.
                continue

        return record

    def history(self, event=None, name=None) -> list:
        """Return recorded events, optionally filtered."""

        records = list(self._history)

        if event is not None:
            key = ToolEvent(event)

            records = [
                record
                for record in records
                if record["event"] == key
            ]

        if name is not None:
            records = [
                record
                for record in records
                if record["tool"] == name
            ]

        return records

    def clear_history(self) -> int:
        """Drop recorded events. Returns how many went."""

        count = len(self._history)

        self._history = []

        return count
