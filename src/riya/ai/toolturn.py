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


_JSON_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean", list: "array", dict: "object"}


def _schema_from_handler(handler) -> dict:
    """Many built-in tools predate input schemas; read the handler's signature."""

    import inspect

    properties: dict = {}
    required: list = []

    try:
        parameters = inspect.signature(handler).parameters.values()

    except (TypeError, ValueError):
        return {"type": "object", "properties": {}}

    for param in parameters:
        if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
            continue

        annotation = param.annotation
        kind = _JSON_TYPES.get(annotation)

        if kind is None and isinstance(annotation, str):
            kind = {"str": "string", "int": "integer", "float": "number", "bool": "boolean"}.get(
                annotation.split("|")[0].strip()
            )

        properties[param.name] = {"type": kind or "string"}

        if param.default is inspect.Parameter.empty:
            required.append(param.name)

    return {"type": "object", "properties": properties, "required": required}


def tool_spec(tool) -> dict:
    """Turn a registry Tool into {name, description, parameters}."""

    schema = dict(tool.input_schema or {})

    if not schema.get("properties"):
        schema = _schema_from_handler(tool.handler)

    schema.setdefault("type", "object")
    schema.setdefault("properties", {})

    description = tool.description
    extra = getattr(tool.metadata, "input_description", "")

    if extra and extra not in description and extra != "No arguments.":
        description = f"{description} Input: {extra}"

    return {"name": tool.name, "description": description, "parameters": schema}
