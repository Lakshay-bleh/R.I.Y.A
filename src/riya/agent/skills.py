"""Skills: a successful multi-step plan saved locally as a named routine.

`riya skill save NAME` stores the steps of the last run; `riya skill run
NAME` replays them through the normal safety checks. If a step fails, the
agent is handed the goal and the old steps and repairs the routine; a
repaired run replaces the stored steps (the skill improves).
"""

from __future__ import annotations

import json
import re
import time

from riya.paths import riya_home
from riya.tools.never_allowed import check_call

NAME = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
PLACEHOLDER = re.compile(r"\{(\w+)\}")


class SkillError(RuntimeError):
    pass


def substitute(value, params: dict):
    if isinstance(value, str):
        return PLACEHOLDER.sub(lambda m: str(params.get(m.group(1), m.group(0))), value)

    if isinstance(value, dict):
        return {k: substitute(v, params) for k, v in value.items()}

    if isinstance(value, list):
        return [substitute(v, params) for v in value]

    return value


class SkillStore:
    def __init__(self, path=None):
        self.path = path

    def _path(self):
        return self.path or riya_home() / "skills.json"

    def _last(self):
        return self._path().with_name("last_run.json")

    def all(self) -> dict:
        try:
            return json.loads(self._path().read_text(encoding="utf-8"))

        except (OSError, ValueError):
            return {}

    def _write(self, data: dict) -> None:
        self._path().write_text(json.dumps(data, indent=2), encoding="utf-8")

    def remember_run(self, goal: str, steps, success: bool) -> None:
        """Keep the last run so it can be saved as a skill."""

        payload = {"goal": goal, "success": success,
                   "steps": [{"tool": s.tool, "arguments": s.arguments} for s in steps if s.ok]}

        try:
            self._last().write_text(json.dumps(payload, default=str), encoding="utf-8")

        except OSError:
            pass

    def last_run(self) -> dict | None:
        try:
            return json.loads(self._last().read_text(encoding="utf-8"))

        except (OSError, ValueError):
            return None

    def save(self, name: str, goal: str, steps: list[dict]) -> dict:
        if not NAME.match(name):
            raise SkillError("Skill names are 1-40 letters, digits, '-' or '_'.")

        if not steps:
            raise SkillError("There are no successful steps to save.")

        data = self.all()
        old = data.get(name, {})
        data[name] = {"goal": goal, "steps": steps, "created": old.get("created", time.time()),
                      "version": old.get("version", 0) + 1, "runs": old.get("runs", 0),
                      "failures": old.get("failures", 0)}
        self._write(data)

        return data[name]

    def save_last(self, name: str) -> dict:
        last = self.last_run()

        if not last or not last["success"]:
            raise SkillError("The last run did not succeed, so there is nothing good to save. Run `riya do` first.")

        return self.save(name, last["goal"], last["steps"])

    def get(self, name: str) -> dict:
        skill = self.all().get(name)

        if skill is None:
            raise SkillError(f"No skill named '{name}'. See: riya skill list")

        return skill

    def delete(self, name: str) -> bool:
        data = self.all()

        if name not in data:
            return False

        del data[name]
        self._write(data)

        return True

    def record(self, name: str, ok: bool) -> None:
        data = self.all()

        if name in data:
            data[name]["runs"] += 1
            data[name]["failures"] += 0 if ok else 1
            self._write(data)


def replay(skill: dict, tools, params: dict | None = None, on_step=None):
    """Run the saved steps in order through the tool service (safety applies).

    Returns (ok, results). Stops at the first failing step.
    """

    results = []

    for index, step in enumerate(skill["steps"], 1):
        arguments = substitute(step["arguments"], params or {})

        if on_step:
            on_step("call", step=index, tool=step["tool"], arguments=arguments)

        blocked = check_call(step["tool"], arguments)

        if blocked:
            results.append((step["tool"], False, f"BLOCKED: '{blocked}' is never allowed."))

            return False, results

        try:
            outcome = tools.execute_tool(step["tool"], **arguments)

        except TypeError as error:
            results.append((step["tool"], False, f"Bad arguments: {error}"))

            return False, results

        text = str(outcome.value) if outcome.success else str(outcome.error)
        results.append((step["tool"], outcome.success, text))

        if on_step:
            on_step("result", ok=outcome.success, output=text)

        if not outcome.success:
            return False, results

    return True, results
