"""RIYA as an MCP server: `riya mcp serve`.

Exposes every RIYA tool (OS control, connectors, memory, installed MCP
servers) and an agent entry point (`riya_do`) to Claude Desktop, Claude Code
or any MCP client, over stdio or HTTP. Safe tools run; dangerous ones are held
for approval on this computer (riya approvals), never run silently.
"""

from __future__ import annotations

import hmac
import json
import re
import secrets
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from riya import __version__
from riya.ai.toolturn import tool_spec
from riya.approvals import Approvals, approvals as default_approvals
from riya.tools.safety import RiskLevel, risk_of

PROTOCOL = "2025-03-26"


def wire_name(name: str) -> str:
    """Claude Desktop only accepts [a-zA-Z0-9_-]."""

    return re.sub(r"[^A-Za-z0-9_-]", "_", name)[:64]


class RiyaMcpServer:
    def __init__(self, service, agent=None, guard: Approvals | None = None, source: str = "mcp"):
        """agent(goal) -> str runs an agent goal (its own safety rules apply)."""

        self.service = service
        self.agent = agent
        self.guard = guard or default_approvals()
        self.source = source

    def _tools(self) -> dict:
        return {wire_name(t.name): t for t in self.service.list_tools(enabled_only=True)}

    def tool_list(self) -> list[dict]:
        out = []

        for wire, tool in self._tools().items():
            spec = tool_spec(tool)
            danger = risk_of(tool) == RiskLevel.DANGEROUS
            out.append({"name": wire, "description": spec["description"] + (" (asks for approval first)" if danger else ""),
                        "inputSchema": spec["parameters"],
                        "annotations": {"readOnlyHint": risk_of(tool) in (RiskLevel.SAFE, RiskLevel.LOW), "destructiveHint": danger}})

        if self.agent:
            out.append({"name": "riya_do", "description": "Give RIYA a goal in plain words; it plans, acts on this computer and reports back.",
                        "inputSchema": {"type": "object", "properties": {"goal": {"type": "string"}}, "required": ["goal"]}})

        return out

    def call_tool(self, wire: str, arguments: dict) -> tuple[str, bool]:
        """Returns (text, is_error)."""

        if wire == "riya_do" and self.agent:
            return str(self.agent(str(arguments.get("goal", "")))), False

        tool = self._tools().get(wire)

        if tool is None:
            return f"No tool named '{wire}'.", True

        if risk_of(tool) == RiskLevel.DANGEROUS:
            hold = self.hold(tool, arguments)

            return (f"HELD for approval (id {hold}). {tool.name} will run only after the user approves it on this "
                    f"computer: riya approvals approve {hold}"), False

        outcome = self.service.execute_tool(tool.name, **arguments)

        if outcome.success:
            value = outcome.value

            return (value if isinstance(value, str) else json.dumps(value, default=str))[:20000], False

        return str(outcome.error), True

    def hold(self, tool, arguments: dict) -> str:
        return self.guard.hold_confirm(self.source)(tool, arguments)

    def handle(self, message: dict) -> dict | None:
        method, ident = message.get("method"), message.get("id")

        def ok(result):
            return {"jsonrpc": "2.0", "id": ident, "result": result}

        def fail(code, text):
            return {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": text}}

        if method == "initialize":
            return ok({"protocolVersion": PROTOCOL, "capabilities": {"tools": {"listChanged": False}},
                       "serverInfo": {"name": "riya", "version": __version__}})

        if method == "ping":
            return ok({})

        if method == "tools/list":
            return ok({"tools": self.tool_list()})

        if method == "tools/call":
            params = message.get("params") or {}
            text, is_error = self.call_tool(str(params.get("name", "")), params.get("arguments") or {})

            return ok({"content": [{"type": "text", "text": text}], "isError": is_error})

        if ident is None:
            return None  # a notification (initialized, cancelled...)

        return fail(-32601, f"Method not found: {method}")


def serve_stdio(server: RiyaMcpServer, stdin=None, stdout=None) -> None:
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout

    for line in stdin:
        line = line.strip()

        if not line:
            continue

        try:
            message = json.loads(line)

        except ValueError:
            continue

        reply = server.handle(message)

        if reply is not None:
            stdout.write(json.dumps(reply) + "\n")
            stdout.flush()


class _Http(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path.split("?")[0] != "/mcp":
            return self._reply(404, {"error": "not found"})

        host = (self.headers.get("Host") or "").split(":")[0]
        expected = f"Bearer {self.server.token}"

        if host not in ("127.0.0.1", "localhost") or not hmac.compare_digest(
                (self.headers.get("Authorization") or "").encode(), expected.encode()):
            return self._reply(401, {"error": "unauthorized"})

        try:
            message = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode())

        except ValueError:
            return self._reply(400, {"error": "bad json"})

        reply = self.server.mcp.handle(message)

        if reply is None:
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()

            return

        self._reply(200, reply)

    def _reply(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class HttpMcpServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, mcp: RiyaMcpServer, port: int = 0, token: str | None = None):
        super().__init__(("127.0.0.1", port), _Http)
        self.mcp = mcp
        self.token = token or secrets.token_urlsafe(24)

    @property
    def port(self) -> int:
        return self.server_address[1]
