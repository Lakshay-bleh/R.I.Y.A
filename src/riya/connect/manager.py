"""Turns saved connections into live RIYA tools."""

from __future__ import annotations

import os
import shlex

from riya.connect.mcp import (
    HttpTransport,
    McpClient,
    McpError,
    StdioTransport,
    result_text,
)
from riya.connect.services import (
    homeassistant_tools,
    mqtt_tools,
    rest_tools,
    serial_tools,
)
from riya.connect.store import ConnectionStore
from riya.tools.definition import Tool


def split_command(text: str) -> list[str]:
    parts = shlex.split(text, posix=os.name != "nt")

    return [p[1:-1] if len(p) > 1 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts]


def mcp_tool(server: str, client: McpClient, spec: dict) -> Tool:
    tool_name = spec["name"]
    annotations = spec.get("annotations") or {}
    # A server that says a tool is read-only is believed; anything else asks first.
    risk = "safe" if annotations.get("readOnlyHint") else "dangerous"
    schema = spec.get("inputSchema") or {"type": "object", "properties": {}}

    def handler(**arguments):
        return result_text(client.call_tool(tool_name, arguments))

    return Tool(
        name=f"mcp.{server}.{tool_name}",
        description=(spec.get("description") or tool_name)[:600] + f" (MCP server '{server}')",
        handler=handler,
        input_schema=schema,
        metadata={
            "version": "1.0.0",
            "author": f"mcp:{server}",
            "category": "mcp",
            "tags": ["mcp", server],
            "capabilities": ["read"] if risk == "safe" else ["write", "network"],
            "input_description": ", ".join(schema.get("properties", {})) or "No arguments.",
            "output_description": "Text returned by the MCP tool.",
            "risk": risk,
        },
    )


class ConnectionManager:
    def __init__(self, store: ConnectionStore | None = None, http_session=None):
        self.store = store or ConnectionStore()
        self.http_session = http_session
        self.clients: dict[str, McpClient] = {}
        self.errors: dict[str, str] = {}

    def _mcp_client(self, name: str, entry: dict) -> McpClient:
        if name in self.clients:
            return self.clients[name]

        if entry.get("url"):
            headers = dict(entry.get("headers") or {})
            secret = self.store.secret(name)

            if secret:
                headers[entry.get("auth_header", "Authorization")] = secret

            transport = HttpTransport(entry["url"], headers, session=self.http_session)

        else:
            transport = StdioTransport(entry["command"], entry.get("env"))

        client = McpClient(transport)
        client.initialize()
        self.clients[name] = client

        return client

    def tools_for(self, name: str, entry: dict) -> list[Tool]:
        kind = entry["kind"]
        secret = self.store.secret(name) if entry.get("has_secret") else None

        if kind == "mcp":
            client = self._mcp_client(name, entry)

            return [mcp_tool(name, client, spec) for spec in client.list_tools()]

        if kind == "http":
            return rest_tools(name, entry, secret, self.http_session)

        if kind == "homeassistant":
            return homeassistant_tools(name, entry, secret, self.http_session)

        if kind == "mqtt":
            return mqtt_tools(name, entry, secret)

        if kind == "serial":
            return serial_tools(name, entry)

        raise ValueError(f"unknown connection kind '{kind}'")

    def tools(self) -> list[Tool]:
        """Tools for every saved connection. A broken one is skipped, not fatal."""

        out: list[Tool] = []
        self.errors.clear()

        for name, entry in self.store.load().items():
            try:
                out.extend(self.tools_for(name, entry))

            except Exception as error:
                self.errors[name] = str(error)

        return out

    def test(self, name: str) -> tuple[bool, str]:
        entry = self.store.get(name)

        if entry is None:
            return False, f"No connection named '{name}'."

        try:
            tools = self.tools_for(name, entry)

        except (McpError, Exception) as error:
            return False, f"{type(error).__name__}: {error}"

        kind = entry["kind"]

        try:
            if kind == "homeassistant":
                states = next(t for t in tools if t.name.endswith(".states")).execute()

                return True, f"Home Assistant answered ({len(states)} entities)"

            if kind == "http":
                get = next(t for t in tools if t.name.endswith(".get"))
                reply = get.execute(path=entry.get("test_path", "/"))

                return reply["status"] < 500, f"HTTP {reply['status']} from {entry['base_url']}"

        except Exception as error:
            return False, f"{type(error).__name__}: {error}"

        return True, f"{len(tools)} tool(s): " + ", ".join(t.name for t in tools[:8])

    def close(self) -> None:
        for client in self.clients.values():
            try:
                client.close()
            except Exception:
                pass

        self.clients.clear()
