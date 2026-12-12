"""A small MCP (Model Context Protocol) client.

Speaks JSON-RPC 2.0 over either:

- stdio: the server is a child process, one JSON message per line
- streamable HTTP: POST each message; the reply is JSON or a text/event-stream

Only what RIYA needs: initialize, tools/list, tools/call.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time

PROTOCOL_VERSION = "2025-03-26"
CLIENT_INFO = {"name": "riya", "version": "1.0.0"}


class McpError(RuntimeError):
    pass


class StdioTransport:
    def __init__(self, command: list[str], env: dict | None = None, cwd: str | None = None):
        self.command = command
        self.env = env or {}
        self.cwd = cwd
        self._proc: subprocess.Popen | None = None
        self._pending: dict[int, dict] = {}
        self._cond = threading.Condition()
        self._closed = False
        self._stderr: list[str] = []

    def start(self) -> None:
        env = dict(os.environ)
        env.update(self.env)

        # On Windows, `npx` is really npx.cmd; which() finds the real file.
        command = list(self.command)
        command[0] = shutil.which(command[0]) or command[0]

        try:
            self._proc = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                env=env,
                cwd=self.cwd,
                bufsize=1,
            )

        except OSError as error:
            raise McpError(f"Could not start '{self.command[0]}': {error}") from error

        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

    def _read_stdout(self) -> None:
        for line in self._proc.stdout:
            line = line.strip()

            if not line:
                continue

            try:
                message = json.loads(line)

            except ValueError:
                continue

            if isinstance(message, dict) and "id" in message and "method" not in message:
                with self._cond:
                    self._pending[message["id"]] = message
                    self._cond.notify_all()

        with self._cond:
            self._closed = True
            self._cond.notify_all()

    def _read_stderr(self) -> None:
        for line in self._proc.stderr:
            self._stderr.append(line.rstrip())
            del self._stderr[:-20]

    def send(self, message: dict) -> None:
        if self._proc is None or self._proc.poll() is not None:
            raise McpError("MCP server is not running" + self._why())

        try:
            self._proc.stdin.write(json.dumps(message) + "\n")
            self._proc.stdin.flush()

        except (BrokenPipeError, OSError) as error:
            raise McpError("MCP server closed its input" + self._why()) from error

    def request(self, message: dict, timeout: float) -> dict:
        self.send(message)
        wanted = message["id"]
        deadline = time.monotonic() + timeout

        with self._cond:
            while wanted not in self._pending:
                remaining = deadline - time.monotonic()

                if self._closed:
                    raise McpError("MCP server exited" + self._why())

                if remaining <= 0:
                    raise McpError(f"MCP request timed out after {timeout:.0f}s")

                self._cond.wait(remaining)

            return self._pending.pop(wanted)

    def _why(self) -> str:
        return f": {self._stderr[-1]}" if self._stderr else ""

    def alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def close(self) -> None:
        proc = self._proc

        if proc is None:
            return

        try:
            proc.stdin.close()
        except OSError:
            pass

        try:
            proc.wait(timeout=2)

        except subprocess.TimeoutExpired:
            proc.terminate()

            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()


class HttpTransport:
    def __init__(self, url: str, headers: dict | None = None, session=None):
        self.url = url
        self.headers = dict(headers or {})
        self._session = session
        self._session_id: str | None = None

    @property
    def session(self):
        if self._session is None:
            import requests

            self._session = requests.Session()

        return self._session

    def start(self) -> None:
        pass

    def _post(self, message: dict, timeout: float):
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            **self.headers,
        }

        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id

        response = self.session.post(self.url, json=message, headers=headers, timeout=timeout)
        session_id = response.headers.get("Mcp-Session-Id")

        if session_id:
            self._session_id = session_id

        if response.status_code >= 400:
            raise McpError(f"MCP HTTP {response.status_code}: {response.text[:200]}")

        return response

    def send(self, message: dict) -> None:
        self._post(message, 30)

    def request(self, message: dict, timeout: float) -> dict:
        response = self._post(message, timeout)
        kind = response.headers.get("Content-Type", "")

        if "text/event-stream" in kind:
            for payload in parse_sse(response.text):
                if isinstance(payload, dict) and payload.get("id") == message["id"]:
                    return payload

            raise McpError("MCP stream ended without a reply")

        try:
            payload = response.json()

        except ValueError as error:
            raise McpError("MCP server sent invalid JSON") from error

        if isinstance(payload, list):
            for item in payload:
                if item.get("id") == message["id"]:
                    return item

            raise McpError("MCP batch had no matching reply")

        return payload

    def close(self) -> None:
        if self._session_id and self._session is not None:
            try:
                self._session.delete(
                    self.url, headers={**self.headers, "Mcp-Session-Id": self._session_id}, timeout=5
                )
            except Exception:
                pass


def parse_sse(text: str):
    """Yield the JSON payload of each server-sent event."""

    data: list[str] = []

    for line in text.splitlines() + [""]:
        if line.startswith("data:"):
            data.append(line[5:].lstrip())

        elif not line and data:
            try:
                yield json.loads("\n".join(data))

            except ValueError:
                pass

            data = []


class McpClient:
    def __init__(self, transport, timeout: float = 30.0):
        self.transport = transport
        self.timeout = timeout
        self._next_id = 0
        self.server_info: dict = {}
        self.initialized = False

    def _rpc(self, method: str, params: dict | None = None, timeout: float | None = None):
        self._next_id += 1
        message = {"jsonrpc": "2.0", "id": self._next_id, "method": method}

        if params is not None:
            message["params"] = params

        reply = self.transport.request(message, timeout or self.timeout)

        if "error" in reply:
            error = reply["error"]
            raise McpError(f"{method}: {error.get('message', error)}")

        return reply.get("result") or {}

    def initialize(self) -> dict:
        self.transport.start()
        result = self._rpc(
            "initialize",
            {"protocolVersion": PROTOCOL_VERSION, "capabilities": {}, "clientInfo": CLIENT_INFO},
        )
        self.server_info = result.get("serverInfo", {})
        self.transport.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.initialized = True

        return result

    def ping(self) -> None:
        self._rpc("ping", None, 10)

    def list_tools(self) -> list[dict]:
        tools: list[dict] = []
        cursor = None

        for _ in range(50):
            result = self._rpc("tools/list", {"cursor": cursor} if cursor else {})
            tools.extend(result.get("tools", []))
            cursor = result.get("nextCursor")

            if not cursor:
                break

        return tools

    def call_tool(self, name: str, arguments: dict | None = None, timeout: float = 120.0) -> dict:
        return self._rpc("tools/call", {"name": name, "arguments": arguments or {}}, timeout)

    def close(self) -> None:
        self.transport.close()


def result_text(result: dict) -> str:
    """Flatten a tools/call result to text; raise if the tool reported an error."""

    parts = []

    for item in result.get("content", []):
        if item.get("type") == "text":
            parts.append(item.get("text", ""))

        elif item.get("type") in ("image", "audio"):
            parts.append(f"[{item['type']} omitted]")

        elif item.get("type") == "resource":
            resource = item.get("resource", {})
            parts.append(resource.get("text") or f"[resource {resource.get('uri', '')}]")

    if not parts and "structuredContent" in result:
        parts.append(json.dumps(result["structuredContent"]))

    text = "\n".join(parts)

    if result.get("isError"):
        raise McpError(text or "tool reported an error")

    return text
