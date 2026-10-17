"""Helpers for defining tools: argument schemas and a Tool factory."""

from __future__ import annotations

import inspect
import types
import typing

from riya.tools.definition import Tool


def props(required=(), **properties) -> dict:
    """Build an object schema: props(["a"], a={"type": "string"}, ...)."""

    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
    }


def s(description: str, **extra) -> dict:
    return {"type": "string", "description": description, **extra}


def n(description: str, **extra) -> dict:
    return {"type": "number", "description": description, **extra}


def i(description: str, **extra) -> dict:
    return {"type": "integer", "description": description, **extra}


def b(description: str) -> dict:
    return {"type": "boolean", "description": description}


def enum(description: str, *values: str) -> dict:
    return {"type": "string", "description": description, "enum": list(values)}


_SIMPLE = {
    str: "string",
    int: "integer",
    float: "number",
    bool: "boolean",
    list: "array",
    dict: "object",
}


def _json_type(annotation) -> str:
    origin = typing.get_origin(annotation)

    if origin in (typing.Union, types.UnionType):
        for arg in typing.get_args(annotation):
            if arg is not type(None):
                return _json_type(arg)

    if origin in (list, tuple, set):
        return "array"

    if origin is dict:
        return "object"

    return _SIMPLE.get(annotation, "string")


def schema_from_handler(handler) -> dict:
    """Derive an input schema from a handler's signature.

    Most of the original builtin tools were registered without a schema, so
    the model had no argument names to work with.
    """

    try:
        signature = inspect.signature(handler)
        hints = typing.get_type_hints(handler)
    except (TypeError, ValueError, NameError):
        return {}

    properties = {}
    required = []

    for name, parameter in signature.parameters.items():
        if name == "self" or parameter.kind in (
            parameter.VAR_POSITIONAL,
            parameter.VAR_KEYWORD,
        ):
            continue

        properties[name] = {"type": _json_type(hints.get(name, str))}

        if parameter.default is inspect.Parameter.empty:
            required.append(name)

    if not properties:
        return {}

    return {"type": "object", "properties": properties, "required": required}


def make_tool(
    name: str,
    description: str,
    handler,
    schema: dict | None = None,
    *,
    risk: str = "moderate",
    category: str = "general",
    tags: tuple = (),
    capabilities: tuple = (),
) -> Tool:
    """Build a Tool with explicit risk.

    Tags with meaning to the agent:
      needs-consent   asked once per session in supervised mode
      always-confirm  asked every time, even in autonomous mode
    """

    return Tool(
        name=name,
        description=description,
        handler=handler,
        input_schema=schema or {},
        metadata={
            "version": "1.0.0",
            "author": "RIYA",
            "category": category,
            "tags": ["builtin", category, *tags],
            "capabilities": list(capabilities),
            "risk": risk,
        },
    )
