from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Any, Dict, Optional


@dataclass
class Tool:
    name: str
    description: str
    func: Callable[..., Any]


class ToolRegistry:
    def __init__(self):
        self._tools: Dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool already registered: {tool.name}")
        self._tools[tool.name] = tool

    def find(self, name: str) -> Optional[Tool]:
        return self._tools.get(name)

    def call(self, name: str, *args, **kwargs) -> Any:
        tool = self.find(name)
        if not tool:
            raise KeyError(f"Tool not found: {name}")
        return tool.func(*args, **kwargs)


__all__ = ["Tool", "ToolRegistry"]
