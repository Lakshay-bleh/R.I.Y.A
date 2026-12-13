"""Glue: choose a brain, build the tools, run a goal. Used by the CLI, the
daemon and the voice loop."""

from __future__ import annotations

import json
import os
import re

from riya.agent.loop import AgentLoop, print_event
from riya.ai.providers import resolve_backend
from riya.connect.manager import ConnectionManager

TRUTHY = {"1", "true", "yes", "on"}
LOCAL_TOOL_LIMIT = 12
CORE_PREFIXES = ("riya.",)


UI_WORDS = re.compile(r"\b(?:click|button|screen|window|settings?|menu|toggle|tab|type into|fill|form|dark mode|checkbox|dropdown|dialog|app)\b", re.I)


def truthy(value) -> bool:
    return str(value).strip().lower() in TRUTHY


def setting(key: str, default=None):
    try:
        from riya.core.config import config

        value = config.get(key)

    except Exception:
        value = None

    return default if value in (None, "") else value


def is_autonomous(flag: bool | None = None) -> bool:
    if flag is not None:
        return bool(flag)

    return truthy(os.environ.get("RIYA_AUTONOMOUS", setting("autonomous", False)))


def get_memory():
    try:
        from riya.ai.api import get_memory_integration

        return get_memory_integration()

    except Exception:
        return None


def is_local(choice) -> bool:
    return choice.provider in ("ollama", "local")


def run_agent(goal, confirm=None, autonomous=None, on_event=print_event, max_steps=12, choice=None,
              memory=None, connections=None, cloud=None, self_check=None, small=False, gate=None, inbox=None, teach=False):
    """Build everything and run one goal in this process. `teach`: when it fails, learn how (riya.agent.selfteach) and keep what it learned."""

    from riya.agent.skills import SkillStore
    from riya.agent.toolset import build_tool_service
    from riya.local import policy
    from riya.local.brain import make_judge
    from riya.local.embeddings import default_embedder, install_memory_embedder
    from riya.local.shortlist import shortlist

    policy.enforce()
    choice = choice or resolve_backend(cloud=cloud, small=small)
    local = is_local(choice)
    memory = memory if memory is not None else get_memory()
    owns_connections = connections is None
    connections = connections or ConnectionManager()
    embedder = default_embedder() if local else None

    if embedder is not None:
        install_memory_embedder(embedder)

    try:
        tools = build_tool_service(memory=memory, connections=connections)

        if local:
            # Small models do best with a short, relevant tool list.
            enabled = tools.list_tools(enabled_only=True)
            keep = {t.name for t in shortlist(goal, enabled, LOCAL_TOOL_LIMIT, embedder)}

            if UI_WORDS.search(goal):
                # doing things in an app's window: the whole read/click/type/window set belongs together
                keep |= {t.name for t in enabled if t.name.startswith(("screen.", "window.")) and t.name != "screen.describe"}

            for tool in enabled:
                if tool.name not in keep:
                    tool.disable()

        judge = make_judge(choice.backend) if (local if self_check is None else self_check) else None
        loop = AgentLoop(
            choice.backend, tools, memory=memory, confirm=confirm,
            autonomous=is_autonomous(autonomous), max_steps=max_steps, on_event=on_event, judge=judge, gate=gate, inbox=inbox,
        )
        teacher = None

        if teach and local:  # learning is local only: never with a cloud brain
            from riya.agent.selfteach import Teacher

            teacher = Teacher(goal, loop, tools, choice.backend, on_event=on_event, memory=memory,
                              brain=(lambda: resolve_backend(cloud=False).backend) if small else None)
            known = teacher.known()  # taught before: just do it, no web, no learning

            if known is not None:
                SkillStore().remember_run(goal, known.steps, True)

                return known

        result = loop.run(goal)

        if teacher is not None and teacher.worth_learning(result):
            result = teacher.learn(result)

        SkillStore().remember_run(goal, result.steps, result.success)

        return result

    finally:
        if owns_connections:
            connections.close()


def run_skill(name, params=None, confirm=None, autonomous=None, on_event=print_event, choice=None, cloud=None):
    """Replay a saved skill; if a step fails, let the agent repair it and keep the fix."""

    from riya.agent.skills import SkillStore, replay
    from riya.agent.toolset import build_tool_service
    from riya.local import policy

    policy.enforce()
    store = SkillStore()
    skill = store.get(name)
    memory = get_memory()
    connections = ConnectionManager()

    try:
        tools = build_tool_service(memory=memory, connections=connections)
        # Reuse the loop's confirmation plumbing so saved steps obey the same safety rules.
        gate = AgentLoop(None, tools, confirm=confirm, autonomous=is_autonomous(autonomous))
        previous = gate._install_safety()

        def step(kind, **data):
            if kind == "call":
                gate._current = (data["tool"], data["arguments"])

            on_event(kind, **data)

        try:
            ok, results = replay(skill, tools, params, step)

        finally:
            tools.api.safety.confirm = previous

        store.record(name, ok)

        if ok:
            return {"ok": True, "repaired": False, "summary": f"Skill '{name}' ran: {len(results)} step(s) succeeded."}

        failed = results[-1]
        hint = (f"{skill['goal']}\n(A saved routine for this failed at step '{failed[0]}': {failed[2][:200]}. "
                f"Its steps were: {json.dumps(skill['steps'])[:1200]}. Work out how to do it now.)")
        result = run_agent(hint, confirm, autonomous, on_event, choice=choice, memory=memory,
                           connections=connections, cloud=cloud, teach=False)

        if result.success and result.steps:
            store.save(name, skill["goal"], [{"tool": s.tool, "arguments": s.arguments} for s in result.steps if s.ok])

        return {"ok": result.success, "repaired": result.success, "summary": result.summary}

    finally:
        connections.close()


def limit_tools(service, goal: str, limit: int) -> None:
    """Small models drown in 70 tool schemas: keep the best matches for the goal."""

    tools = service.list_tools(enabled_only=True)

    if len(tools) <= limit:
        return

    words = {w for w in goal.lower().replace("?", " ").replace(",", " ").split() if len(w) > 2}

    def score(tool) -> int:
        text = f"{tool.name} {tool.description}".lower().replace("_", " ").replace(".", " ")

        return sum(1 for w in words if w in text) + (5 if tool.name.startswith(CORE_PREFIXES) else 0)

    ranked = sorted(tools, key=score, reverse=True)

    for tool in ranked[limit:]:
        tool.disable()
