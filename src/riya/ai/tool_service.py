from __future__ import annotations

from riya.tools.api import ToolAPI
from riya.tools.definition import Tool


class ToolService:
    def __init__(self, api: ToolAPI | None = None):
        self.api = api or ToolAPI()

    def register_tool(
        self,
        name: str,
        description: str,
        handler,
        metadata: dict | None = None,
        replace: bool = False,
    ) -> Tool:
        return self.api.create(
            name=name,
            description=description,
            handler=handler,
            metadata=metadata,
            replace=replace,
        )

    def execute_tool(self, name: str, /, *args, **kwargs):
        result = self.api.execute(name, *args, **kwargs)
        return result

    def list_tools(self, enabled_only: bool = False):
        return self.api.list(enabled_only=enabled_only)

    def get_tool(self, name: str):
        return self.api.get(name)


__all__ = ["ToolService"]
