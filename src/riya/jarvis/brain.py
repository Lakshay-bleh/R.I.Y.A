"""The thinking part: given a conversation and tools, decide the next step.

A Brain performs exactly one turn. The Agent owns the loop, the tool
execution and every safety decision, so a Brain can be swapped (Claude,
a local GGUF model, a scripted test double) without touching any of that.

Conversation history is kept in Anthropic block format:
  user      -> str | [{"type": "tool_result", ...}, ...]
  assistant -> whatever Brain.think() returned in Step.raw
"""

from __future__ import annotations

import json
import os
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class Step:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    # Stored in the history verbatim (Claude's thinking blocks must be
    # passed back unchanged).
    raw: Any = None
    # end | tool_use | refusal | truncated
    stop: str = "end"


class Brain(ABC):
    name = "brain"
    # Whether tool results may carry images.
    vision = False
    # Rough budget before the Agent compacts the history.
    context_chars = 400_000

    @abstractmethod
    def think(self, system: str, messages: list, tools: list) -> Step:
        raise NotImplementedError


# ------------------------------------------------------------------
# Claude
# ------------------------------------------------------------------

def wire_name(name: str) -> str:
    """Claude tool names allow [a-zA-Z0-9_-] only; RIYA's use dots."""

    return name.replace(".", "__")


def tool_name(wire: str) -> str:
    return wire.replace("__", ".")


def has_claude_credentials() -> bool:
    return bool(
        os.environ.get("ANTHROPIC_API_KEY")
        or os.environ.get("ANTHROPIC_AUTH_TOKEN")
    )


class ClaudeBrain(Brain):
    name = "claude"
    vision = True

    def __init__(
        self,
        model: str = "claude-opus-5-5",
        effort: str = "",
        max_tokens: int = 8000,
        fallbacks: bool = True,
        client=None,
    ):
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self.fallbacks = fallbacks
        self._client = client

    @property
    def client(self):
        if self._client is None:
            import anthropic

            self._client = anthropic.Anthropic()

        return self._client

    @staticmethod
    def _tool_defs(tools: list) -> list[dict]:
        definitions = []

        for tool in tools:
            schema = tool.input_schema or {
                "type": "object",
                "properties": {},
            }

            definitions.append({
                "name": wire_name(tool.name),
                "description": tool.description,
                "input_schema": schema,
            })

        return definitions

    def _request(self, system, messages, tools, use_fallbacks: bool):
        params = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": system,
            "messages": messages,
            # Agent loops re-send a growing prefix; cache it.
            "cache_control": {"type": "ephemeral"},
        }

        if tools:
            params["tools"] = self._tool_defs(tools)

        if self.effort:
            params["output_config"] = {"effort": self.effort}

        if use_fallbacks:
            return self.client.beta.messages.create(
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                **params,
            )

        return self.client.messages.create(**params)

    def think(self, system: str, messages: list, tools: list) -> Step:
        try:
            response = self._request(system, messages, tools, self.fallbacks)

        except Exception as error:
            # The fallback parameter is a beta surface; if the API rejects
            # it, keep working without it rather than losing the assistant.
            if self.fallbacks and type(error).__name__ == "BadRequestError":
                self.fallbacks = False
                response = self._request(system, messages, tools, False)
            else:
                raise

        # Check the stop reason before touching content: a declined
        # request carries no usable blocks.
        if response.stop_reason == "refusal":
            return Step(
                text="That request was declined by the model's safety filter.",
                stop="refusal",
            )

        text_parts = []
        calls = []

        for block in response.content:
            if block.type == "text":
                text_parts.append(block.text)

            elif block.type == "tool_use":
                calls.append(
                    ToolCall(block.id, tool_name(block.name), dict(block.input))
                )

        if response.stop_reason == "max_tokens" and calls:
            # A cut-off tool call has incomplete input; do not run it.
            return Step(
                text="My answer was cut off before I could finish.",
                raw=None,
                stop="truncated",
            )

        return Step(
            text="\n".join(text_parts).strip(),
            tool_calls=calls,
            raw=response.content,
            stop="tool_use" if calls else "end",
        )


# ------------------------------------------------------------------
# Local model (offline)
# ------------------------------------------------------------------

LOCAL_PROTOCOL = (
    "\n\nYou act by replying with ONE JSON object and nothing else.\n"
    'To use a tool: {"tool": "<name>", "arguments": {...}}\n'
    'To answer the user: {"tool": null, "final": "<your answer>"}\n'
    "Use tools to find out facts instead of guessing. After a tool result "
    "arrives, either call another tool or give the final answer.\n"
)


def _describe_tools(tools: list) -> str:
    lines = ["Tools:"]

    for tool in tools:
        properties = (tool.input_schema or {}).get("properties", {})
        required = set((tool.input_schema or {}).get("required", []))
        args = ", ".join(
            f"{key}{'*' if key in required else ''}:{spec.get('type', 'any')}"
            for key, spec in properties.items()
        )
        lines.append(f"- {tool.name}({args}): {tool.description}")

    return "\n".join(lines)


def _block_value(block, key, default=None):
    if isinstance(block, dict):
        return block.get(key, default)

    return getattr(block, key, default)


def _flatten(messages: list) -> list[dict]:
    """Render block-format history as plain role/content chat messages."""

    flat = []

    for message in messages:
        content = message["content"]

        if isinstance(content, str):
            flat.append({"role": message["role"], "content": content})
            continue

        parts = []

        for block in content:
            kind = _block_value(block, "type")

            if kind == "tool_result":
                inner = _block_value(block, "content", "")

                if isinstance(inner, list):
                    inner = " ".join(
                        _block_value(b, "text", "")
                        for b in inner
                        if _block_value(b, "type") == "text"
                    )

                parts.append(f"Tool result: {inner}")

            elif kind == "text":
                parts.append(_block_value(block, "text", ""))

        flat.append({"role": message["role"], "content": "\n".join(parts)})

    return flat


def parse_json_object(text: str):
    """Pull the first JSON object out of model output."""

    try:
        return json.loads(text)
    except ValueError:
        pass

    match = re.search(r"\{.*\}", text, re.S)

    if match:
        try:
            return json.loads(match.group(0))
        except ValueError:
            return None

    return None


class LocalBrain(Brain):
    name = "local"
    vision = False
    # Small local context windows fill quickly.
    context_chars = 6_000

    def __init__(self, manager, generate=None):
        self.manager = manager
        self._generate = generate
        self._counter = 0

    def _chat(self, messages: list[dict], tools: list) -> str:
        if self._generate is not None:
            return self._generate(messages, tools)

        from riya.ai.generation import GenerationConfig

        config = GenerationConfig(max_tokens=400, temperature=0.2)
        backend = self.manager.backend

        try:
            from llama_cpp import LlamaGrammar
            from riya.ai.backends.llama_cpp import LlamaCppBackend

            if isinstance(backend, LlamaCppBackend) and backend.is_loaded():
                schema = {
                    "type": "object",
                    "properties": {
                        "tool": {
                            "type": ["string", "null"],
                            "enum": [t.name for t in tools] + [None],
                        },
                        "arguments": {"type": "object"},
                        "final": {"type": "string"},
                    },
                    "required": ["tool"],
                }
                grammar = LlamaGrammar.from_json_schema(json.dumps(schema))
                raw = backend._model.create_chat_completion(
                    messages=messages,
                    max_tokens=config.max_tokens,
                    temperature=config.temperature,
                    grammar=grammar,
                    stream=False,
                )

                return raw["choices"][0]["message"]["content"]
        except ImportError:
            pass

        return self.manager.chat(messages, config).text

    def think(self, system: str, messages: list, tools: list) -> Step:
        prompt = system + LOCAL_PROTOCOL + _describe_tools(tools)
        chat = [{"role": "system", "content": prompt}] + _flatten(messages)

        reply = self._chat(chat, tools)
        decision = parse_json_object(reply)

        known = {tool.name for tool in tools}

        if (
            isinstance(decision, dict)
            and decision.get("tool") in known
            and isinstance(decision.get("arguments", {}), dict)
        ):
            self._counter += 1

            return Step(
                tool_calls=[
                    ToolCall(
                        f"local_{self._counter}",
                        decision["tool"],
                        decision.get("arguments", {}),
                    )
                ],
                raw=reply,
                stop="tool_use",
            )

        if isinstance(decision, dict) and isinstance(decision.get("final"), str):
            text = decision["final"]
        else:
            text = reply.strip()

        return Step(text=text, raw=reply, stop="end")


# ------------------------------------------------------------------
# Test double
# ------------------------------------------------------------------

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
                {
                    "type": "tool_use",
                    "id": call.id,
                    "name": wire_name(call.name),
                    "input": call.arguments,
                }
                for call in step.tool_calls
            ]

        return step


def build_brain(settings, manager_factory=None) -> Brain:
    """Choose a brain from settings and what is available."""

    choice = settings.brain

    if choice == "auto":
        choice = "claude" if has_claude_credentials() else "local"

    if choice == "claude":
        if not has_claude_credentials():
            raise RuntimeError(
                "No Anthropic credentials. Set ANTHROPIC_API_KEY, or use the "
                "offline model with: jarvis config brain local"
            )

        return ClaudeBrain(
            model=settings.model,
            effort=settings.effort,
            max_tokens=settings.max_tokens,
            fallbacks=settings.fallbacks,
        )

    if manager_factory is None:
        from riya.ai.api import get_chat_service

        # get_chat_service() also registers and loads the first stored model.
        def manager_factory():
            return get_chat_service().manager

    manager = manager_factory()

    if manager.active_model is None:
        raise RuntimeError(
            "No brain available. Set ANTHROPIC_API_KEY for Claude, or "
            "download a local model with the `model` command."
        )

    return LocalBrain(manager)
