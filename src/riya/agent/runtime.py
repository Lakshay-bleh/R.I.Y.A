"""Glue: choose a brain, build the tools, run a goal. Used by the CLI, the
daemon and the voice loop."""

from __future__ import annotations

import os

from riya.agent.loop import AgentLoop, print_event
from riya.ai.providers import resolve_backend
from riya.connect.manager import ConnectionManager

TRUTHY = {"1", "true", "yes", "on"}
LOCAL_TOOL_LIMIT = 24
CORE_PREFIXES = ("riya.",)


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


def run_agent(goal, confirm=None, autonomous=None, on_event=print_event, max_steps=12, choice=None,
              memory=None, connections=None):
    """Build everything and run one goal in this process."""

    from riya.agent.toolset import build_tool_service

    choice = choice or resolve_backend()
    memory = memory if memory is not None else get_memory()
    owns_connections = connections is None
    connections = connections or ConnectionManager()

    try:
        tools = build_tool_service(memory=memory, connections=connections)

        if not choice.native_tools or choice.provider in ("ollama", "local"):
            limit_tools(tools, goal, LOCAL_TOOL_LIMIT)

        loop = AgentLoop(
            choice.backend, tools, memory=memory, confirm=confirm,
            autonomous=is_autonomous(autonomous), max_steps=max_steps, on_event=on_event,
        )

        return loop.run(goal)

    finally:
        if owns_connections:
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
