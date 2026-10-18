"""The thinking part: given a conversation and tools, decide the next step.

A Brain performs exactly one turn. The Agent owns the loop, tool execution
and every safety decision, so brains are interchangeable (a local model, a
scripted test double) without touching any of that.

History is kept in a neutral block format that every runtime is converted to:
  user      -> str | [{"type": "tool_result", "tool_use_id", "content"}, ...]
              (content may be a list holding an {"type": "image"} block)
  assistant -> str | [{"type": "text"} | {"type": "tool_use", "id", "name", "input"}]
"""

from __future__ import annotations

import difflib
import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from .transports import (
    Reply,
    ToolsUnsupported,
    TransportError,
    strip_thinking,
    transport_for,
)


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class Step:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    raw: Any = None  # stored in the history verbatim
    stop: str = "end"  # end | tool_use | refusal | truncated


class Brain(ABC):
    name = "brain"
    vision = False  # can tool results carry images?
    context_chars = 20_000  # rough budget before the Agent compacts history
    max_tools: int | None = None  # tools shown per request; None = all

    @abstractmethod
    def think(self, system: str, messages: list, tools: list) -> Step:
        raise NotImplementedError


# ----------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------

def wire_name(name: str) -> str:
    """Function names local models handle best are plain identifiers."""

    return name.replace(".", "_")


def _get(block, key, default=None):
    return block.get(key, default) if isinstance(block, dict) else getattr(block, key, default)


def parse_json_object(text: str):
    # strict=False: tolerate raw control characters inside strings, which
    # local models occasionally emit.
    try:
        value = json.loads(text, strict=False)
        return value if isinstance(value, dict) else None
    except ValueError:
        pass

    match = re.search(r"\{.*\}", text, re.S)

    if match:
        try:
            value = json.loads(match.group(0), strict=False)
            return value if isinstance(value, dict) else None
        except ValueError:
            return None

    return None


_TOOL_TAG = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)


def extract_text_tool_call(text: str) -> tuple[str, dict] | None:
    """Some models print their tool call as text instead of using the API.

    Handles Hermes/Qwen `<tool_call>{...}</tool_call>` and a bare
    {"name": ..., "arguments": {...}} object.
    """

    tagged = _TOOL_TAG.search(text)
    data = parse_json_object(tagged.group(1)) if tagged else None

    if data is None:
        data = parse_json_object(text.strip()) if text.strip().startswith("{") else None

    if not data:
        return None

    name = data.get("name") or data.get("tool")
    arguments = data.get("arguments", data.get("parameters", {}))

    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except ValueError:
            return None

    if isinstance(name, str) and isinstance(arguments, dict):
        return name, arguments

    return None


def resolve_tool_name(given: str, tools: list) -> str:
    """Map what the model wrote back to a real tool name."""

    by_wire = {wire_name(t.name): t.name for t in tools}
    names = {t.name for t in tools}

    if given in by_wire:
        return by_wire[given]

    if given in names:
        return given

    close = difflib.get_close_matches(given, list(by_wire), n=1, cutoff=0.85)

    return by_wire[close[0]] if close else given


def tool_definitions(tools: list) -> list[dict]:
    return [
        {
            "name": wire_name(tool.name),
            "description": tool.description,
            "parameters": tool.input_schema or {"type": "object", "properties": {}},
        }
        for tool in tools
    ]


# ----------------------------------------------------------------------
# neutral history -> runtime messages
# ----------------------------------------------------------------------

def _result_parts(block) -> tuple[str, list[str]]:
    content = _get(block, "content", "")

    if isinstance(content, str):
        return content, []

    text = " ".join(_get(b, "text", "") for b in content if _get(b, "type") == "text")
    images = [
        _get(_get(b, "source", {}), "data")
        for b in content if _get(b, "type") == "image"
    ]

    return text, images


def _assistant_parts(content) -> tuple[str, list[dict]]:
    if isinstance(content, str):
        return content, []

    text = "\n".join(_get(b, "text", "") for b in content if _get(b, "type") == "text")
    calls = [
        {"id": _get(b, "id"), "name": _get(b, "name"), "input": _get(b, "input", {})}
        for b in content if _get(b, "type") == "tool_use"
    ]

    return text, calls


def to_runtime_messages(messages: list, kind: str, *, native: bool, images: bool) -> list[dict]:
    """Render neutral history for a runtime.

    kind: "ollama" | "openai" | "gguf". native: use tool roles/tool_calls;
    otherwise tool use is rendered as plain JSON/text turns (schema mode).
    images: pass screenshots to the model (it can see).
    """

    out: list[dict] = []
    names: dict[str, str] = {}

    def user_message(text: str, pictures: list[str]) -> dict:
        if not pictures or not images:
            return {"role": "user", "content": text}

        if kind == "ollama":
            return {"role": "user", "content": text, "images": pictures}

        return {"role": "user", "content": [{"type": "text", "text": text}] + [
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{p}"}}
            for p in pictures
        ]}

    for message in messages:
        content = message["content"]

        if message["role"] == "assistant":
            text, calls = _assistant_parts(content)

            for call in calls:
                names[call["id"]] = call["name"]

            if not calls:
                out.append({"role": "assistant", "content": text})
            elif native and kind == "ollama":
                out.append({"role": "assistant", "content": text, "tool_calls": [
                    {"function": {"name": wire_name(c["name"]), "arguments": c["input"]}}
                    for c in calls
                ]})
            elif native:
                out.append({"role": "assistant", "content": text or None, "tool_calls": [
                    {"id": c["id"], "type": "function", "function": {
                        "name": wire_name(c["name"]), "arguments": json.dumps(c["input"])}}
                    for c in calls
                ]})
            else:
                actions = "\n".join(
                    json.dumps({"tool": c["name"], "arguments": c["input"]}) for c in calls
                )
                out.append({"role": "assistant", "content": (text + "\n" + actions).strip()})

            continue

        if isinstance(content, str):
            out.append({"role": "user", "content": content})
            continue

        pictures: list[str] = []

        for block in content:
            kind_of = _get(block, "type")

            if kind_of == "text":
                out.append({"role": "user", "content": _get(block, "text", "")})
            elif kind_of == "tool_result":
                text, found = _result_parts(block)
                call_id = _get(block, "tool_use_id")
                pictures += found

                if native and kind == "ollama":
                    out.append({"role": "tool", "content": text,
                                "tool_name": wire_name(names.get(call_id, ""))})
                elif native:
                    out.append({"role": "tool", "tool_call_id": call_id, "content": text})
                else:
                    out.append({"role": "user",
                                "content": f"Tool result ({names.get(call_id, '?')}): {text}"})

        # Tool messages cannot carry images, so screenshots follow as a user turn.
        if pictures and images:
            out.append(user_message("Screenshot from the tool above.", pictures))

    return out


# ----------------------------------------------------------------------
# schema-constrained mode
# ----------------------------------------------------------------------

PROTOCOL = (
    "\n\nYou act by replying with ONE JSON object and nothing else.\n"
    '- To use a tool: {"thought": "<one short sentence>", "tool": "<tool name>", "arguments": {...}}\n'
    '- To answer the user: {"thought": "<one short sentence>", "tool": null, "final": "<your answer>"}\n'
    "Use tools to find things out instead of guessing. After a tool result arrives, "
    "call another tool or give the final answer.\n\nTools:\n"
)


def describe_tools(tools: list) -> str:
    lines = []

    for tool in tools:
        schema = tool.input_schema or {}
        required = set(schema.get("required", []))
        args = ", ".join(
            f"{k}{'*' if k in required else ''}: {v.get('type', 'any')}"
            for k, v in schema.get("properties", {}).items()
        )
        lines.append(f"- {tool.name}({args}): {tool.description}")

    return "\n".join(lines)


THOUGHT = {"type": "string", "maxLength": 200}


def action_schema(tools: list, detailed: bool = True) -> dict:
    """JSON schema of a legal reply: either a call to a real tool with
    arguments shaped like that tool's schema, or a final answer."""

    final = {
        "type": "object",
        "properties": {
            "thought": THOUGHT,
            "tool": {"type": "null"},
            "final": {"type": "string"},
        },
        "required": ["thought", "tool", "final"],
    }

    if not detailed:
        return {
            "type": "object",
            "properties": {
                "thought": THOUGHT,
                "tool": {"type": ["string", "null"], "enum": [t.name for t in tools] + [None]},
                "arguments": {"type": "object"},
                "final": {"type": "string"},
            },
            "required": ["thought", "tool"],
        }

    branches = []

    for tool in tools:
        arguments = tool.input_schema or {"type": "object", "properties": {}}
        branches.append({
            "type": "object",
            "properties": {
                "thought": THOUGHT,
                "tool": {"const": tool.name},
                "arguments": arguments,
            },
            "required": ["thought", "tool", "arguments"],
        })

    return {"anyOf": branches + [final]}


# ----------------------------------------------------------------------
# the local brain
# ----------------------------------------------------------------------

class ChatBrain(Brain):
    """A local model as the brain, over any of the transports.

    Native tool calling is used when the model supports it. Otherwise (or if
    the server rejects tools) replies are constrained to a JSON schema, which
    guarantees well-formed calls with valid arguments from any model.
    """

    def __init__(self, model, transport=None, *, num_ctx: int = 8192,
                 temperature: float = 0.2, max_tokens: int = 1024,
                 think: bool = False, tool_mode: str = "auto", max_tools: int | None = None,
                 settings=None):
        self.model = model
        self.transport = transport or transport_for(model, settings)
        self.num_ctx = num_ctx
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.think_enabled = think
        self.tool_mode = tool_mode
        self.max_tools = max_tools
        self.name = model.id
        self.vision = bool(model.vision)
        self.context_chars = int(num_ctx * 3.0 * 0.55)
        self._schema_only = False
        self._counter = 0

    @property
    def native(self) -> bool:
        if self._schema_only or self.tool_mode == "schema":
            return False

        if self.tool_mode == "native":
            return self.transport.native_tools

        return self.transport.native_tools and self.model.tools is not False

    def _chat(self, messages, **kwargs) -> Reply:
        return self.transport.chat(
            self.model, messages, temperature=self.temperature,
            max_tokens=self.max_tokens, num_ctx=self.num_ctx,
            think=self.think_enabled, **kwargs,
        )

    def think(self, system: str, messages: list, tools: list) -> Step:
        if tools and self.native:
            try:
                return self._think_native(system, messages, tools)
            except ToolsUnsupported:
                # Remember, and answer this turn the schema way.
                self._schema_only = True

        return self._think_schema(system, messages, tools)

    def _runtime(self, messages, native: bool) -> list[dict]:
        return to_runtime_messages(
            messages, self.model.kind if self.model.kind != "gguf" else "gguf",
            native=native, images=self.vision,
        )

    def _next_id(self) -> str:
        self._counter += 1

        return f"call_{self._counter}"

    def _step(self, text: str, calls: list[tuple[str, dict]], thought: str = "") -> Step:
        text = strip_thinking(text)
        blocks = []

        if text:
            blocks.append({"type": "text", "text": text})

        tool_calls = []

        for name, arguments in calls:
            call = ToolCall(self._next_id(), name, arguments)
            tool_calls.append(call)
            blocks.append({"type": "tool_use", "id": call.id, "name": name, "input": arguments})

        if not text and not tool_calls:
            # Typically a reasoning model that spent its whole token budget
            # thinking. Say so rather than answering with silence.
            return Step(
                text="The model returned an empty reply (it may have run out of tokens "
                     "while thinking). Try again, or raise max_tokens.",
                stop="truncated",
            )

        return Step(
            text=text, tool_calls=tool_calls, raw=blocks,
            stop="tool_use" if tool_calls else "end",
        )

    def _think_native(self, system, messages, tools) -> Step:
        chat = [{"role": "system", "content": system}] + self._runtime(messages, True)
        reply = self._chat(chat, tools=tool_definitions(tools))
        calls = [
            (resolve_tool_name(c["name"], tools), c["arguments"]) for c in reply.tool_calls
        ]

        if not calls:
            printed = extract_text_tool_call(strip_thinking(reply.text))

            if printed:
                calls = [(resolve_tool_name(printed[0], tools), printed[1])]
                return self._step("", calls)

        return self._step(reply.text if not calls else strip_thinking(reply.text), calls)

    def _think_schema(self, system, messages, tools) -> Step:
        prompt = system + (PROTOCOL + describe_tools(tools) if tools else "")
        chat = [{"role": "system", "content": prompt}] + self._runtime(messages, False)

        if not tools:
            return self._step(self._chat(chat).text, [])

        try:
            reply = self._chat(chat, schema=action_schema(tools))
        except ToolsUnsupported:
            raise
        except TransportError:
            # A runtime that cannot compile the detailed schema still takes the simple one.
            reply = self._chat(chat, schema=action_schema(tools, detailed=False))

        decision = parse_json_object(strip_thinking(reply.text))
        known = {t.name for t in tools}

        if decision is None and reply.text.lstrip().startswith("{"):
            # Cut off mid-reply (hit the token limit): never show half a JSON object.
            return Step(
                text="My reply was cut off before I could finish. Try again, or raise max_tokens.",
                stop="truncated",
            )

        if decision:
            name = decision.get("tool")

            if isinstance(name, str):
                name = resolve_tool_name(name, tools)

                if name in known and isinstance(decision.get("arguments", {}), dict):
                    return self._step("", [(name, decision.get("arguments", {}))])

            if isinstance(decision.get("final"), str):
                return self._step(decision["final"], [])

        return self._step(reply.text, [])


# ----------------------------------------------------------------------
# test double
# ----------------------------------------------------------------------

class ScriptedBrain(Brain):
    """Plays back a fixed list of Steps. For tests and offline demos."""

    name = "scripted"
    vision = True

    def __init__(self, steps: list[Step]):
        self.steps = list(steps)
        self.calls: list[dict] = []

    def think(self, system: str, messages: list, tools: list) -> Step:
        self.calls.append({
            "system": system,
            "messages": list(messages),
            "tools": [tool.name for tool in tools],
        })

        if not self.steps:
            return Step(text="(script finished)")

        step = self.steps.pop(0)

        if step.raw is None:
            step.raw = [{"type": "text", "text": step.text}] + [
                {"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments}
                for c in step.tool_calls
            ]

        return step


# ----------------------------------------------------------------------
# vision helper
# ----------------------------------------------------------------------

class Vision:
    """Describes an image with a vision model, for brains that cannot see."""

    def __init__(self, model, transport=None, num_ctx: int = 8192, settings=None):
        self.model = model
        self.transport = transport or transport_for(model, settings)
        self.num_ctx = num_ctx

    def describe(self, image_b64: str, question: str = "") -> str:
        ask = question or (
            "Describe this screenshot for someone who cannot see it: the open "
            "windows, any readable text, and every clickable control with its "
            "approximate pixel position as (x, y)."
        )
        if self.model.kind == "ollama":
            content = {"role": "user", "content": ask, "images": [image_b64]}
        else:
            content = {"role": "user", "content": [
                {"type": "text", "text": ask},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_b64}"}},
            ]}

        reply = self.transport.chat(
            self.model, [content], temperature=0.1, max_tokens=700, num_ctx=self.num_ctx,
        )

        return strip_thinking(reply.text)


# ----------------------------------------------------------------------
# assembling the local stack
# ----------------------------------------------------------------------

@dataclass
class Stack:
    brain: Brain
    fast: Brain | None = None
    vision: Vision | None = None
    embed: Any = None
    roles: Any = None
    models: list = field(default_factory=list)


def context_for(model, budget, settings) -> int:
    if getattr(settings, "num_ctx", 0):
        return int(settings.num_ctx)

    wanted = 16384 if budget.capacity_mb >= 12000 else 8192

    return min(wanted, model.context or wanted)


def build_stack(settings, models=None, budget=None) -> Stack:
    from .models import choose_roles, discover, hardware_budget, recommend

    budget = budget or hardware_budget()
    models = models if models is not None else discover(settings)
    roles = choose_roles(models, budget, settings)

    if roles.brain is None:
        lines = ["No local model found. Install one, for example with Ollama (https://ollama.com):"]
        lines += [f"  ollama pull {name}    # {role}: {why}" for role, name, why in recommend(budget)[:2]]
        lines.append("then run `jarvis models` to check. GGUF files in ./models or ~/.riya/models also work.")
        raise RuntimeError("\n".join(lines))

    def brain_for(model) -> ChatBrain:
        return ChatBrain(
            model, num_ctx=context_for(model, budget, settings),
            think=getattr(settings, "think", False),
            tool_mode=getattr(settings, "tool_mode", "auto"),
            max_tools=getattr(settings, "max_tools", None), settings=settings,
        )

    main = brain_for(roles.brain)
    fast = main if roles.fast is None or roles.fast.key == roles.brain.key else brain_for(roles.fast)
    vision = None

    if not main.vision and roles.vision is not None:
        vision = Vision(roles.vision, num_ctx=context_for(roles.vision, budget, settings), settings=settings)

    return Stack(main, fast, vision, roles.embed, roles, models)
