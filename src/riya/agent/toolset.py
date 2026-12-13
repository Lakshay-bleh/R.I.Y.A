"""The tools the agent may use: built-ins, OS control, saved connections, memory."""

from __future__ import annotations

from riya.ai.tool_service import ToolService
from riya.connect.manager import ConnectionManager
from riya.devices.phone import create_phone_tools
from riya.tools.api import ToolAPI
from riya.tools.builtin.connectivity import create_connectivity_tools
from riya.tools.builtin.reach import create_reach_tools
from riya.tools.builtin.sysaccess import create_system_access_tools
from riya.tools.builtin.logins import create_login_tools
from riya.tools.builtin.media import create_media_tools
from riya.tools.builtin.hardware import create_device_tools, create_sound_tools
from riya.tools.builtin.screen import create_screen_tools
from riya.tools.builtin.apptools import create_app_tools
from riya.tools.builtin.messaging import create_messaging_tools
from riya.tools.builtin.web import create_web_tools
from riya.tools.builtin import (
    create_application_tools,
    create_filesystem_tools,
    create_network_tools,
    create_oscontrol_tools,
    create_process_tools,
    create_system_info_tools,
)
from riya.tools.definition import Tool
from riya.tools.registry import ToolRegistry
from riya.tools.safety import SafetyPolicy


def memory_tools(memory) -> list[Tool]:
    def remember(text: str, importance: int = 1):
        memory.remember(text, importance=int(importance), tags=["agent"])

        return "Remembered."

    def recall(query: str):
        return memory.recall(query, 5)

    def meta(risk, caps):
        return {
            "version": "1.0.0",
            "author": "RIYA",
            "category": "memory",
            "tags": ["builtin", "memory"],
            "capabilities": caps,
            "input_description": "text or query",
            "output_description": "Memory result.",
            "risk": risk,
        }

    return [
        Tool(
            name="riya.remember",
            description="Save a fact about the user or this computer for later.",
            handler=remember,
            input_schema={
                "type": "object",
                "properties": {"text": {"type": "string"}, "importance": {"type": "integer"}},
                "required": ["text"],
            },
            metadata=meta("low", ["write"]),
        ),
        Tool(
            name="riya.recall",
            description="Search saved memories for facts relevant to a question.",
            handler=recall,
            input_schema={
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
            metadata=meta("safe", ["read"]),
        ),
    ]


def build_tool_service(memory=None, connections: ConnectionManager | None = None, extra=()) -> ToolService:
    registry = ToolRegistry()

    for tool in create_application_tools():
        registry.register(tool)

    # process.kill is reachable only through app.close, which resolves a
    # friendly name server-side (see riya.ai.api).
    for tool in create_process_tools():
        if tool.name != "process.kill":
            registry.register(tool)

    for factory in (create_system_info_tools, create_network_tools, create_web_tools, create_filesystem_tools, create_oscontrol_tools, create_screen_tools,
                    create_sound_tools, create_messaging_tools, create_app_tools, create_device_tools, create_connectivity_tools, create_media_tools, create_reach_tools, create_system_access_tools, create_login_tools):
        for tool in factory():
            registry.register(tool)

    for tool in create_phone_tools():
        registry.register(tool)

    # the fuller Android toolset replaces the first few phone.* tools with the same names
    from riya.tools.builtin.android import create_android_tools

    for tool in create_android_tools():
        registry.register(tool, replace=True)

    # tools RIYA made for itself, and the tools to make more
    from riya.forge import Forge, forge_tools

    forge = Forge()

    for tool in forge_tools(forge, lambda made: registry.register(made, replace=True)):
        registry.register(tool)

    for tool in forge.tools():
        registry.register(tool, replace=True)

    # packs RIYA built for software installed later: they never replace a tool that already exists
    from riya.tools.builtin.apptools import learned_tools

    for tool in learned_tools():
        try:
            registry.register(tool)

        except Exception:
            pass

    if memory is not None:
        for tool in memory_tools(memory):
            registry.register(tool)

    if connections is not None:
        for tool in connections.tools():
            registry.register(tool, replace=True)

    for tool in extra:
        registry.register(tool, replace=True)

    return ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy()))
