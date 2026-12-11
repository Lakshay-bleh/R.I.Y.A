"""Tool calling for backends that have none (local GGUF via llama.cpp).

The model is asked to answer with one JSON object per turn:

    {"tool": "<name>", "arguments": {...}}     call a tool
    {"final": "<plain-words summary>"}         finish

Parsing is forgiving (code fences, text around the JSON). Anything that does
not parse is treated as a plain final answer rather than an error.
"""

from __future__ import annotations

import json
import re

from riya.ai.generation import GenerationConfig
from riya.ai.toolturn import ToolCall, ToolTurn

PROTOCOL = (
    "You can use tools. Reply with ONE JSON object and nothing else.\n"
    'To use a tool: {"tool": "<name>", "arguments": {...}}\n'
    'To finish: {"final": "<short plain summary for the user>"}\n'
    "Use the tool results you are shown; do not invent them."
)


def describe_tools(tools: list[dict]) -> str:
    lines = ["Available tools:"]

    for spec in tools:
        props = (spec["parameters"] or {}).get("properties", {})
        required = set((spec["parameters"] or {}).get("required", []))
        args = ", ".join(
            f"{key}{'*' if key in required else ''}: {(val or {}).get('type', 'any')}"
            for key, val in props.items()
        )
        lines.append(f"- {spec['name']}({args}): {spec['description']}")

    return "\n".join(lines)


def extract_json(text: str) -> dict | None:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)

    candidates = [fence.group(1)] if fence else []
    candidates.append(text)

    start = text.find("{")
    end = text.rfind("}")

    if start != -1 and end > start:
        candidates.append(text[start : end + 1])

    for candidate in candidates:
        try:
            value = json.loads(candidate)

        except ValueError:
            continue

        if isinstance(value, dict):
            return value

    return None


class JsonToolBackend:
    """Wraps any ModelBackend and gives it chat_with_tools()."""

    supports_tools = True

    def __init__(self, backend):
        self.backend = backend
        self._counter = 0

    def chat_with_tools(self, messages, tools, config=None) -> ToolTurn:
        config = config or GenerationConfig(temperature=0.2, max_tokens=512)
        flat = self._flatten(messages, tools)
        reply = self.backend.chat(flat, config).text
        data = extract_json(reply)

        if data is None:
            return ToolTurn(text=reply.strip(), finish_reason="stop")

        if data.get("tool"):
            self._counter += 1
            arguments = data.get("arguments")

            return ToolTurn(
                tool_calls=[
                    ToolCall(
                        f"local_{self._counter}",
                        str(data["tool"]),
                        arguments if isinstance(arguments, dict) else {},
                    )
                ],
                finish_reason="tool_use",
            )

        return ToolTurn(text=str(data.get("final", reply)).strip(), finish_reason="stop")

    @staticmethod
    def _flatten(messages, tools) -> list[dict]:
        out = []

        for message in messages:
            role = message["role"]

            if role == "system":
                content = message["content"] + "\n\n" + PROTOCOL
                if tools:
                    content += "\n\n" + describe_tools(tools)
                out.append({"role": "system", "content": content})

            elif role == "assistant" and message.get("tool_calls"):
                call = message["tool_calls"][0]
                out.append(
                    {
                        "role": "assistant",
                        "content": json.dumps(
                            {"tool": call["name"], "arguments": call.get("arguments") or {}}
                        ),
                    }
                )

            elif role == "tool":
                out.append(
                    {
                        "role": "user",
                        "content": f"Tool result ({message.get('name', 'tool')}): {message['content']}",
                    }
                )

            else:
                out.append({"role": role, "content": message.get("content", "")})

        return out
