"""Provider-neutral shapes for model-driven tool calling.

Messages use one neutral format and each backend converts it to its
provider's wire format:

    {"role": "system" | "user", "content": str}
    {"role": "assistant", "content": str, "tool_calls": [ToolCall.to_dict()]}
    {"role": "tool", "tool_call_id": str, "name": str, "content": str}
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "arguments": self.arguments}


@dataclass
class ToolTurn:
    """One model turn: some text, and zero or more tool calls."""

    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None

    # Provider-specific data that must be echoed back next turn
    # (e.g. Gemini thought signatures).
    raw: dict | None = None

    def to_message(self) -> dict:
        message = {
            "role": "assistant",
            "content": self.text,
            "tool_calls": [call.to_dict() for call in self.tool_calls],
        }

        if self.raw:
            message["raw"] = self.raw

        return message


def tool_spec(tool) -> dict:
    """Turn a registry Tool into {name, description, parameters}."""

    schema = dict(tool.input_schema or {})

    if "type" not in schema:
        schema = {"type": "object", "properties": schema.get("properties", {})}

    return {
        "name": tool.name,
        "description": tool.description,
        "parameters": schema,
    }
