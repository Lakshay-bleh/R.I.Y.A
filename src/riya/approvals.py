"""Approvals: holds waiting for a yes, and a history of changes with undo.

Two stores in ~/.riya:

- holds.json    actions waiting for a yes (created when nobody can be asked:
                the daemon, automations, MCP clients, other devices)
- changes.jsonl every write a connector made, with the old values and a
                recipe to put things back

A hold can be approved from the CLI (`riya approvals approve ID`), by voice
("approve"), or in the local web UI. Approving runs the saved call once.
"""

from __future__ import annotations

import json
import threading
import time
import uuid

from riya.connect.secrets import scrub
from riya.paths import riya_home, write_text_atomic

HOLD_TTL = 24 * 3600
_lock = threading.Lock()


def _jsonable(value):
    return json.loads(json.dumps(value, default=str))


def _park_password(hold_id: str, tool: str, arguments: dict) -> dict:
    """A held logins.* call keeps its password in the vault, not in holds.json."""

    if tool.startswith("logins.") and arguments.get("password"):
        from riya.connect.secrets import set_secret

        set_secret(f"hold/{hold_id}/password", arguments["password"])

        return {**arguments, "password": f"@vault:hold/{hold_id}/password"}

    return arguments


def _unpark_password(hold_id: str, arguments: dict) -> dict:
    ref = arguments.get("password")

    if isinstance(ref, str) and ref.startswith("@vault:hold/"):
        from riya.connect.secrets import delete_secret, get_secret

        name = ref[len("@vault:"):]
        value = get_secret(name) or ""
        delete_secret(name)

        return {**arguments, "password": value}

    return arguments


class Approvals:
    def __init__(self, home=None):
        self.home = home

    def _dir(self):
        return self.home or riya_home()

    # ---------------------------------------------------------------- holds

    def _holds(self) -> list[dict]:
        try:
            return json.loads((self._dir() / "holds.json").read_text(encoding="utf-8"))

        except (OSError, ValueError):
            return []

    def _save_holds(self, holds: list[dict]) -> None:
        write_text_atomic(self._dir() / "holds.json", json.dumps(holds, indent=2))

    def hold(self, source: str, tool: str, arguments: dict, summary: str = "", preview: str = "") -> str:
        """Park an action until someone approves it. Returns the hold id."""

        hold_id = uuid.uuid4().hex[:8]
        arguments = _park_password(hold_id, tool, arguments)

        with _lock:
            holds = self._holds()
            hold = {"id": hold_id, "created": time.time(), "source": source, "tool": tool,
                    "arguments": _jsonable(arguments), "summary": scrub(summary), "preview": scrub(preview),
                    "status": "pending", "result": ""}
            holds.append(hold)
            self._save_holds(holds[-200:])

        return hold["id"]

    def holds(self, status: str | None = None) -> list[dict]:
        now = time.time()
        out = []

        for hold in self._holds():
            if hold["status"] == "pending" and now - hold["created"] > HOLD_TTL:
                hold["status"] = "expired"

            if status is None or hold["status"] == status:
                out.append(hold)

        return out

    def get_hold(self, hold_id: str) -> dict | None:
        return next((h for h in self.holds() if h["id"] == hold_id), None)

    def _update_hold(self, hold_id: str, **fields) -> None:
        with _lock:
            holds = self._holds()

            for hold in holds:
                if hold["id"] == hold_id:
                    hold.update(fields)

            self._save_holds(holds)

    def deny(self, hold_id: str) -> bool:
        hold = self.get_hold(hold_id)

        if not hold or hold["status"] != "pending":
            return False

        _unpark_password(hold_id, hold["arguments"])
        self._update_hold(hold_id, status="denied")

        return True

    def approve(self, hold_id: str, service) -> dict:
        """Run a pending hold once through `service` (a ToolService)."""

        hold = self.get_hold(hold_id)

        if hold is None:
            raise KeyError(f"No hold '{hold_id}'")

        if hold["status"] != "pending":
            raise ValueError(f"Hold {hold_id} is already {hold['status']}")

        # The user said yes: allow exactly this one call through the safety gate.
        service.api.safety.approvals.approve(hold["tool"], once=True)
        outcome = service.execute_tool(hold["tool"], **_unpark_password(hold_id, hold["arguments"]))
        service.api.safety.approvals.revoke(hold["tool"])
        text = scrub(str(outcome.value) if outcome.success else str(outcome.error))[:2000]
        self._update_hold(hold_id, status="applied" if outcome.success else "failed", result=text,
                          decided=time.time())

        return self.get_hold(hold_id)

    def newest_pending(self) -> dict | None:
        pending = self.holds("pending")

        return pending[-1] if pending else None

    def hold_confirm(self, source: str):
        """A confirm callback for places nobody can be asked (daemon, automations,
        MCP clients, other devices): the call is parked as a hold and its id is
        returned, which the agent loop reports back as "held for approval"."""

        def confirm(tool, arguments):
            preview = ""
            show = getattr(tool, "preview", None)

            if show:
                try:
                    preview = show(arguments)

                except Exception:
                    preview = ""

            args = ", ".join(f"{k}={v!r}" for k, v in arguments.items())

            return self.hold(source, tool.name, arguments, f"{tool.name}({args})", preview)

        return confirm

    # -------------------------------------------------------------- changes

    def _changes_file(self):
        return self._dir() / "changes.jsonl"

    def record_change(self, provider: str, tool: str, op: str, target: str, before, after, undo: dict | None) -> str:
        entry = {"id": uuid.uuid4().hex[:8], "time": time.time(), "provider": provider, "tool": tool, "op": op,
                 "target": target, "before": _jsonable(before), "after": _jsonable(after), "undo": _jsonable(undo),
                 "status": "applied"}

        with _lock:
            with open(self._changes_file(), "a", encoding="utf-8") as handle:
                handle.write(scrub(json.dumps(entry)) + "\n")

        return entry["id"]

    def changes(self, limit: int = 50) -> list[dict]:
        try:
            lines = self._changes_file().read_text(encoding="utf-8").splitlines()

        except OSError:
            return []

        entries = {}
        order = []

        for line in lines:
            try:
                entry = json.loads(line)

            except ValueError:
                continue

            if entry["id"] not in entries:
                order.append(entry["id"])

            entries[entry["id"]] = entry

        return [entries[i] for i in order][-limit:]

    def get_change(self, change_id: str) -> dict | None:
        return next((c for c in self.changes(10 ** 6) if c["id"] == change_id), None)

    def _mark(self, change: dict, status: str) -> None:
        change = dict(change, status=status)

        with _lock:
            with open(self._changes_file(), "a", encoding="utf-8") as handle:
                handle.write(json.dumps(change) + "\n")

    def undo(self, change_id: str, service) -> str:
        """Put a change back, if it recorded how."""

        change = self.get_change(change_id)

        if change is None:
            raise KeyError(f"No change '{change_id}'")

        if change["status"] == "undone":
            raise ValueError("That change was already undone.")

        recipe = change.get("undo")

        if not recipe:
            raise ValueError("This change cannot be undone automatically (the service gave no way back).")

        service.api.safety.approvals.approve(recipe["tool"], once=True)
        outcome = service.execute_tool(recipe["tool"], **recipe["arguments"])
        service.api.safety.approvals.revoke(recipe["tool"])

        if not outcome.success:
            raise RuntimeError(f"Undo failed: {scrub(str(outcome.error))}")

        self._mark(change, "undone")

        return f"Undone: {change['op']} on {change['target']}"


_default = Approvals()


def approvals() -> Approvals:
    return _default
