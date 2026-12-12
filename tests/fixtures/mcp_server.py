"""A tiny MCP server over stdio, for tests. JSON-RPC 2.0, one message per line."""

import json
import sys

TOOLS = [
    {
        "name": "echo",
        "description": "Echo the text back.",
        "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "add",
        "description": "Add two numbers.",
        "inputSchema": {
            "type": "object",
            "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
            "required": ["a", "b"],
        },
    },
    {"name": "getenv", "description": "Return an environment variable.", "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "boom", "description": "Always fails.", "inputSchema": {"type": "object", "properties": {}}},
]


def reply(message_id, result=None, error=None):
    body = {"jsonrpc": "2.0", "id": message_id}

    if error is not None:
        body["error"] = error
    else:
        body["result"] = result

    sys.stdout.write(json.dumps(body) + "\n")
    sys.stdout.flush()


def main():
    for line in sys.stdin:
        line = line.strip()

        if not line:
            continue

        message = json.loads(line)
        method = message.get("method")

        if method == "initialize":
            reply(message["id"], {
                "protocolVersion": "2025-03-26",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "riya-test-server", "version": "1.0"},
            })

        elif method == "ping":
            reply(message["id"], {})

        elif method == "tools/list":
            reply(message["id"], {"tools": TOOLS})

        elif method == "tools/call":
            params = message["params"]
            args = params.get("arguments", {})

            if params["name"] == "echo":
                reply(message["id"], {"content": [{"type": "text", "text": args["text"]}]})

            elif params["name"] == "add":
                reply(message["id"], {"content": [{"type": "text", "text": str(args["a"] + args["b"])}]})

            elif params["name"] == "getenv":
                import os

                reply(message["id"], {"content": [{"type": "text", "text": os.environ.get(args["name"], "")}]})

            elif params["name"] == "boom":
                reply(message["id"], {"content": [{"type": "text", "text": "it broke"}], "isError": True})

            else:
                reply(message["id"], error={"code": -32602, "message": "unknown tool"})

        elif "id" in message:
            reply(message["id"], error={"code": -32601, "message": f"no method {method}"})


main()
