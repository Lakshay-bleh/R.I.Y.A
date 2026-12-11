"""Reliable tool use for small local models.

Small models are poor at free-form tool calling but good at filling in a
JSON shape. So every turn is generated under a JSON schema (Ollama's
`format`, which llama.cpp turns into a grammar): the reply can only be
"call tool X with arguments valid for X" or "final answer". A repair step
handles the rare reply that is still wrong, and few-shot examples show the
shape. A two-tier brain sends planning and checking to a bigger local model
when the machine has one.
"""

from __future__ import annotations

import json

from riya.ai.backend import ModelBackend
from riya.ai.generation import GenerationConfig
from riya.ai.model import Model
from riya.ai.response import ModelResponse
from riya.ai.toolturn import ToolCall, ToolTurn
from riya.agent.adapter import extract_json
from riya.local.ollama import OllamaClient, OllamaError

_KEEP = {"type", "properties", "required", "enum", "items", "description"}
MAX_REPAIRS = 2

PROTOCOL = (
    "You operate this computer by calling tools. Reply with ONE JSON object and nothing else.\n"
    'To use a tool: {"tool": "<name>", "arguments": {...}}\n'
    'When finished: {"final": "<short plain summary>"}\n'
    "Use only the tools listed. Read each tool result before the next step; never invent results."
)


def clean_schema(schema, depth: int = 0):
    """Reduce a tool's parameter schema to what constrained decoding handles."""

    if not isinstance(schema, dict) or depth > 4:
        return {"type": "string"}

    out = {k: v for k, v in schema.items() if k in _KEEP}
    out.setdefault("type", "object" if "properties" in out else "string")

    if "properties" in out:
        out["properties"] = {k: clean_schema(v, depth + 1) for k, v in out["properties"].items()}
        out["required"] = [r for r in out.get("required", []) if r in out["properties"]]

        if not out["required"]:
            del out["required"]

    if "items" in out:
        out["items"] = clean_schema(out["items"], depth + 1)

    out.pop("description", None)

    return out


def action_schema(tools: list[dict]) -> dict:
    options = [
        {
            "type": "object",
            "properties": {
                "tool": {"type": "string", "enum": [spec["name"]]},
                "arguments": clean_schema(spec["parameters"]),
            },
            "required": ["tool", "arguments"],
        }
        for spec in tools
    ]
    options.append({"type": "object", "properties": {"final": {"type": "string"}}, "required": ["final"]})

    return {"anyOf": options}


def _dummy(schema) -> object:
    kind = (schema or {}).get("type", "string")

    if "enum" in (schema or {}):
        return schema["enum"][0]

    return {"integer": 30, "number": 1.5, "boolean": True, "array": [], "object": {}}.get(kind, "example")


def few_shot(tools: list[dict]) -> str:
    lines = ["Examples of replies:"]

    for spec in tools[:2]:
        props = (spec["parameters"] or {}).get("properties", {})
        required = (spec["parameters"] or {}).get("required", list(props)[:1])
        args = {key: _dummy(props.get(key)) for key in required}
        lines.append(json.dumps({"tool": spec["name"], "arguments": args}))

    lines.append(json.dumps({"final": "Done: the battery is at 80% and the volume is 40."}))

    return "\n".join(lines)


def describe(tools: list[dict]) -> str:
    lines = ["Tools:"]

    for spec in tools:
        props = (spec["parameters"] or {}).get("properties", {})
        required = set((spec["parameters"] or {}).get("required", []))
        args = ", ".join(f"{k}{'*' if k in required else ''}: {(v or {}).get('type', 'any')}" for k, v in props.items())
        lines.append(f"- {spec['name']}({args}): {spec['description'][:160]}")

    return "\n".join(lines)


def to_chat(messages: list[dict], tools: list[dict]) -> list[dict]:
    out = []

    for m in messages:
        role = m["role"]

        if role == "system":
            extra = f"\n\n{PROTOCOL}\n\n{describe(tools)}\n\n{few_shot(tools)}" if tools else ""
            out.append({"role": "system", "content": m["content"] + extra})

        elif role == "assistant" and m.get("tool_calls"):
            c = m["tool_calls"][0]
            out.append({"role": "assistant",
                        "content": json.dumps({"tool": c["name"], "arguments": c.get("arguments") or {}})})

        elif role == "tool":
            out.append({"role": "user", "content": f"Tool result from {m.get('name', 'tool')}: {m['content']}"})

        else:
            out.append({"role": role, "content": m.get("content", "")})

    return out


def validate(data, names: set[str]) -> str | None:
    """Why this reply is unusable, or None."""

    if not isinstance(data, dict):
        return "the reply was not a JSON object"

    if "final" in data:
        return None if isinstance(data["final"], str) else "'final' must be text"

    if data.get("tool") not in names:
        return f"'tool' must be one of: {', '.join(sorted(names))}"

    if not isinstance(data.get("arguments", {}), dict):
        return "'arguments' must be an object"

    return None


class OllamaBrain(ModelBackend):
    """A local Ollama model that always answers in valid tool-call JSON."""

    supports_tools = True

    def __init__(self, model: str, client: OllamaClient | None = None, num_ctx: int = 4096):
        self.model_name = model
        self.client = client or OllamaClient()
        self.num_ctx = num_ctx
        self.repairs = 0

    # -- ModelBackend ---------------------------------------------------

    def load(self, model: Model) -> None:
        if model.name:
            self.model_name = model.name

    def unload(self) -> None:
        pass

    def is_loaded(self) -> bool:
        return bool(self.model_name)

    def _options(self, config: GenerationConfig) -> dict:
        return {"temperature": min(config.temperature, 0.3), "num_predict": config.max_tokens, "num_ctx": self.num_ctx}

    def chat(self, messages, config):
        reply = self.client.chat(self.model_name, to_chat(messages, []), options=self._options(config))

        return ModelResponse(text=reply["message"]["content"].strip())

    def generate(self, prompt, config):
        return self.chat([{"role": "user", "content": prompt}], config)

    def stream(self, prompt, config):
        yield self.generate(prompt, config).text

    def stream_chat(self, messages, config):
        yield self.chat(messages, config).text

    # -- tools ----------------------------------------------------------

    def chat_with_tools(self, messages, tools, config=None) -> ToolTurn:
        config = config or GenerationConfig(temperature=0.1, max_tokens=512)

        if not tools:
            return ToolTurn(text=self.chat(messages, config).text, finish_reason="stop")

        names = {spec["name"] for spec in tools}
        schema = action_schema(tools)
        chat = to_chat(messages, tools)
        problem = "no reply"
        raw = ""

        for attempt in range(MAX_REPAIRS + 1):
            reply = self.client.chat(self.model_name, chat, fmt=schema, options=self._options(config))
            raw = reply["message"]["content"]
            data = extract_json(raw)
            problem = validate(data, names)

            if problem is None:
                return self._turn(data)

            self.repairs += 1
            chat = chat + [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": f"That reply is invalid: {problem}. Reply again with one valid JSON object."},
            ]

        # Still unusable: do not loop forever, answer honestly.
        return ToolTurn(text=raw.strip() or f"I could not form a valid action ({problem}).", finish_reason="stop")

    @staticmethod
    def _turn(data: dict) -> ToolTurn:
        if "final" in data:
            return ToolTurn(text=data["final"].strip(), finish_reason="stop")

        call = ToolCall(f"local_{abs(hash(json.dumps(data, sort_keys=True))) % 10**8}", data["tool"],
                        data.get("arguments") or {})

        return ToolTurn(tool_calls=[call], finish_reason="tool_use")


JUDGE_SCHEMA = {
    "type": "object",
    "properties": {"achieved": {"type": "boolean"}, "reason": {"type": "string"}},
    "required": ["achieved", "reason"],
}


def make_judge(backend):
    """A self-check using the local model: was the goal really achieved?"""

    target = getattr(backend, "planner", backend)

    def judge(goal, steps, summary):
        evidence = "\n".join(f"- {s.tool} {'ok' if s.ok else 'FAILED'}: {s.output[:200]}" for s in steps[-8:])
        prompt = (f"Goal: {goal}\nWhat was done:\n{evidence}\nThe assistant's summary: {summary}\n"
                  "Judge strictly from the tool results above: was the goal fully achieved? "
                  'Reply JSON {"achieved": true/false, "reason": "<one sentence>"}.')
        messages = [{"role": "user", "content": prompt}]

        if isinstance(target, OllamaBrain):
            reply = target.client.chat(target.model_name, messages, fmt=JUDGE_SCHEMA,
                                       options={"temperature": 0, "num_predict": 120, "num_ctx": target.num_ctx})
            data = extract_json(reply["message"]["content"])

        else:
            data = extract_json(target.chat(messages, GenerationConfig(temperature=0, max_tokens=120)).text)

        if not isinstance(data, dict) or "achieved" not in data:
            return True, ""

        return bool(data["achieved"]), str(data.get("reason", ""))

    return judge


class TieredBrain:
    """Fast small model for routine steps; bigger model to plan and to check.

    The planner takes the first turn (the plan), any verification turn and
    the final summary; the fast model handles the tool-calling in between.
    """

    supports_tools = True

    def __init__(self, fast, planner):
        self.fast = fast
        self.planner = planner
        self.model_name = f"{fast.model_name}+{planner.model_name}"

    def pick(self, messages, tools):
        no_tool_results = not any(m["role"] == "tool" for m in messages)
        verifying = messages and messages[-1]["role"] == "user" and "verify" in messages[-1]["content"].lower() \
            and any(m["role"] == "tool" for m in messages)

        return self.planner if (no_tool_results or verifying or not tools) else self.fast

    def chat_with_tools(self, messages, tools, config=None):
        return self.pick(messages, tools).chat_with_tools(messages, tools, config)

    def chat(self, messages, config):
        return self.planner.chat(messages, config)

    def is_loaded(self) -> bool:
        return True


__all__ = ["OllamaBrain", "OllamaError", "TieredBrain", "action_schema", "clean_schema"]
