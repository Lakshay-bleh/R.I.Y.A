"""Cloud model backends over plain HTTP with native tool calling.

Three wire formats cover almost everything:

- AnthropicBackend      Anthropic Messages API
- OpenAICompatBackend   OpenAI Chat Completions; also Groq, OpenRouter,
                        Ollama (http://localhost:11434/v1) and others
- GeminiBackend         Google Gemini generateContent

All of them implement ModelBackend, plus chat_with_tools() which returns a
ToolTurn. API keys come from the caller (env vars or the RIYA secret store);
nothing is hard-coded.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Iterator

from riya.ai.backend import ModelBackend
from riya.ai.generation import GenerationConfig
from riya.ai.model import Model
from riya.ai.response import ModelResponse
from riya.ai.toolturn import ToolCall, ToolTurn

ANTHROPIC_URL = "https://api.anthropic.com"
GEMINI_URL = "https://generativelanguage.googleapis.com"
ANTHROPIC_DEFAULT_MODEL = "claude-sonnet-5-5"
ANTHROPIC_FAST_MODEL = "claude-haiku-5-5"
GEMINI_DEFAULT_MODEL = "gemini-2.5-flash"

_RETRY_STATUS = {429, 500, 502, 503, 529}


class BackendError(RuntimeError):
    """A cloud call failed. Never contains the API key."""


def safe_tool_name(name: str) -> str:
    """Providers only accept [A-Za-z0-9_-]{1,64}; 'os.volume' -> 'os_volume'."""

    return re.sub(r"[^A-Za-z0-9_-]", "_", name)[:64]


class HttpBackend(ModelBackend):
    """Shared plumbing: session, retries, plain-text generate/chat."""

    provider = "http"

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        session=None,
        timeout: float = 120.0,
        retries: int = 2,
        sleep=time.sleep,
    ):
        self.api_key = api_key
        self.model_name = model
        self.base_url = (base_url or self.default_base_url).rstrip("/")
        self.timeout = timeout
        self.retries = retries
        self._sleep = sleep
        self._session = session

    default_base_url = ""

    supports_tools = True

    @property
    def session(self):
        if self._session is None:
            import requests

            self._session = requests.Session()

        return self._session

    # -- ModelBackend ------------------------------------------------

    def load(self, model: Model) -> None:
        if model.name:
            self.model_name = model.name

    def unload(self) -> None:
        pass

    def is_loaded(self) -> bool:
        return bool(self.model_name)

    def generate(self, prompt: str, config: GenerationConfig) -> ModelResponse:
        return self.chat([{"role": "user", "content": prompt}], config)

    def stream(self, prompt: str, config: GenerationConfig) -> Iterator[str]:
        yield self.generate(prompt, config).text

    def chat(self, messages: list[dict], config: GenerationConfig) -> ModelResponse:
        turn = self.chat_with_tools(messages, [], config)

        return ModelResponse(
            text=turn.text,
            prompt_tokens=turn.prompt_tokens,
            completion_tokens=turn.completion_tokens,
            finish_reason=turn.finish_reason,
        )

    def stream_chat(self, messages: list[dict], config: GenerationConfig) -> Iterator[str]:
        yield self.chat(messages, config).text

    # -- tool calling --------------------------------------------------

    def chat_with_tools(
        self,
        messages: list[dict],
        tools: list[dict],
        config: GenerationConfig | None = None,
    ) -> ToolTurn:
        config = config or GenerationConfig()

        if not self.model_name:
            raise BackendError(f"{self.provider}: no model selected")

        names = {safe_tool_name(spec["name"]): spec["name"] for spec in tools}
        url, headers, body = self._request(messages, tools, config)
        data = self._post(url, headers, body)
        turn = self._parse(data)

        for call in turn.tool_calls:
            call.name = names.get(call.name, call.name)

        return turn

    def _request(self, messages, tools, config):
        raise NotImplementedError

    def _parse(self, data) -> ToolTurn:
        raise NotImplementedError

    def _post(self, url: str, headers: dict, body: dict) -> dict:
        last = "no response"

        for attempt in range(self.retries + 1):
            try:
                response = self.session.post(
                    url, headers=headers, json=body, timeout=self.timeout
                )

            except Exception as error:
                last = f"{type(error).__name__}: {self._scrub(str(error))}"

            else:
                if response.status_code < 400:
                    try:
                        return response.json()

                    except ValueError as error:
                        raise BackendError(f"{self.provider}: bad JSON reply") from error

                last = f"HTTP {response.status_code}: {self._scrub(response.text[:300])}"

                if response.status_code not in _RETRY_STATUS:
                    break

            if attempt < self.retries:
                self._sleep(min(2 ** attempt, 8))

        raise BackendError(f"{self.provider} request failed ({last})")

    def _scrub(self, text: str) -> str:
        if self.api_key:
            text = text.replace(self.api_key, "***")

        return text


# ======================================================================
# Anthropic
# ======================================================================


class AnthropicBackend(HttpBackend):
    provider = "anthropic"
    default_base_url = ANTHROPIC_URL

    def __init__(self, api_key=None, model=ANTHROPIC_DEFAULT_MODEL, **kwargs):
        super().__init__(api_key=api_key, model=model, **kwargs)

    @staticmethod
    def convert_messages(messages: list[dict]) -> tuple[str, list[dict]]:
        system_parts = []
        out: list[dict] = []

        def push(role, blocks):
            # Anthropic wants alternating roles; merge neighbours.
            if out and out[-1]["role"] == role:
                out[-1]["content"].extend(blocks)
            else:
                out.append({"role": role, "content": list(blocks)})

        for message in messages:
            role = message["role"]

            if role == "system":
                system_parts.append(message["content"])

            elif role == "user":
                push("user", [{"type": "text", "text": message["content"]}])

            elif role == "assistant":
                blocks = []

                if message.get("content"):
                    blocks.append({"type": "text", "text": message["content"]})

                for call in message.get("tool_calls") or []:
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": call["id"],
                            "name": safe_tool_name(call["name"]),
                            "input": call.get("arguments") or {},
                        }
                    )

                if blocks:
                    push("assistant", blocks)

            elif role == "tool":
                push(
                    "user",
                    [
                        {
                            "type": "tool_result",
                            "tool_use_id": message["tool_call_id"],
                            "content": message["content"],
                        }
                    ],
                )

        return "\n\n".join(system_parts), out

    def _request(self, messages, tools, config):
        system, converted = self.convert_messages(messages)

        body = {
            "model": self.model_name,
            "max_tokens": config.max_tokens,
            "temperature": min(config.temperature, 1.0),
            "messages": converted,
        }

        if system:
            body["system"] = system

        if tools:
            body["tools"] = [
                {
                    "name": safe_tool_name(spec["name"]),
                    "description": spec["description"],
                    "input_schema": spec["parameters"],
                }
                for spec in tools
            ]

        headers = {
            "x-api-key": self.api_key or "",
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

        return f"{self.base_url}/v1/messages", headers, body

    def _parse(self, data) -> ToolTurn:
        text = []
        calls = []

        for block in data.get("content") or []:
            if block.get("type") == "text":
                text.append(block.get("text", ""))

            elif block.get("type") == "tool_use":
                calls.append(
                    ToolCall(block["id"], block["name"], block.get("input") or {})
                )

        usage = data.get("usage") or {}

        return ToolTurn(
            text="".join(text),
            tool_calls=calls,
            finish_reason=data.get("stop_reason"),
            prompt_tokens=usage.get("input_tokens"),
            completion_tokens=usage.get("output_tokens"),
        )


# ======================================================================
# OpenAI-compatible (OpenAI, Groq, OpenRouter, Ollama, ...)
# ======================================================================


class OpenAICompatBackend(HttpBackend):
    provider = "openai"
    default_base_url = "https://api.openai.com/v1"

    def __init__(self, api_key=None, model=None, base_url=None, extra_body=None, **kwargs):
        super().__init__(api_key=api_key, model=model, base_url=base_url, **kwargs)
        self.extra_body = dict(extra_body or {})

    @staticmethod
    def convert_messages(messages: list[dict]) -> list[dict]:
        out = []

        for message in messages:
            role = message["role"]

            if role == "assistant" and message.get("tool_calls"):
                out.append(
                    {
                        "role": "assistant",
                        "content": message.get("content") or None,
                        "tool_calls": [
                            {
                                "id": call["id"],
                                "type": "function",
                                "function": {
                                    "name": safe_tool_name(call["name"]),
                                    "arguments": json.dumps(call.get("arguments") or {}),
                                },
                            }
                            for call in message["tool_calls"]
                        ],
                    }
                )

            elif role == "tool":
                out.append(
                    {
                        "role": "tool",
                        "tool_call_id": message["tool_call_id"],
                        "content": message["content"],
                    }
                )

            else:
                out.append({"role": role, "content": message.get("content", "")})

        return out

    def _request(self, messages, tools, config):
        body = {
            "model": self.model_name,
            "messages": self.convert_messages(messages),
            "temperature": config.temperature,
            "max_tokens": config.max_tokens,
        }

        if tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": safe_tool_name(spec["name"]),
                        "description": spec["description"],
                        "parameters": spec["parameters"],
                    },
                }
                for spec in tools
            ]

        body.update(self.extra_body)

        headers = {"content-type": "application/json"}

        if self.api_key:
            headers["authorization"] = f"Bearer {self.api_key}"

        return f"{self.base_url}/chat/completions", headers, body

    def _parse(self, data) -> ToolTurn:
        choices = data.get("choices") or []

        if not choices:
            raise BackendError(f"{self.provider}: reply had no choices")

        choice = choices[0]
        message = choice.get("message") or {}
        calls = []

        for index, call in enumerate(message.get("tool_calls") or []):
            function = call.get("function") or {}
            raw_args = function.get("arguments") or "{}"

            if isinstance(raw_args, str):
                try:
                    arguments = json.loads(raw_args) if raw_args.strip() else {}

                except ValueError:
                    arguments = {}

            else:
                arguments = raw_args

            calls.append(
                ToolCall(
                    call.get("id") or f"call_{index}",
                    function.get("name", ""),
                    arguments if isinstance(arguments, dict) else {},
                )
            )

        usage = data.get("usage") or {}

        return ToolTurn(
            text=message.get("content") or "",
            tool_calls=calls,
            finish_reason=choice.get("finish_reason"),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
        )


# ======================================================================
# Gemini
# ======================================================================

_GEMINI_DROP = {"additionalProperties", "$schema", "default", "title", "examples"}


def gemini_schema(schema):
    """Gemini accepts only an OpenAPI subset; strip the rest."""

    if isinstance(schema, dict):
        return {
            key: gemini_schema(value)
            for key, value in schema.items()
            if key not in _GEMINI_DROP
        }

    if isinstance(schema, list):
        return [gemini_schema(item) for item in schema]

    return schema


class GeminiBackend(HttpBackend):
    provider = "gemini"
    default_base_url = GEMINI_URL

    def __init__(self, api_key=None, model=GEMINI_DEFAULT_MODEL, **kwargs):
        super().__init__(api_key=api_key, model=model, **kwargs)

    @staticmethod
    def convert_messages(messages: list[dict]) -> tuple[str, list[dict]]:
        system_parts = []
        contents: list[dict] = []

        def push(role, parts):
            if contents and contents[-1]["role"] == role:
                contents[-1]["parts"].extend(parts)
            else:
                contents.append({"role": role, "parts": list(parts)})

        for message in messages:
            role = message["role"]

            if role == "system":
                system_parts.append(message["content"])

            elif role == "user":
                push("user", [{"text": message["content"]}])

            elif role == "assistant":
                raw = (message.get("raw") or {}).get("gemini_parts")

                if raw:
                    push("model", raw)
                    continue

                parts = []

                if message.get("content"):
                    parts.append({"text": message["content"]})

                for call in message.get("tool_calls") or []:
                    parts.append(
                        {
                            "functionCall": {
                                "name": safe_tool_name(call["name"]),
                                "args": call.get("arguments") or {},
                            }
                        }
                    )

                if parts:
                    push("model", parts)

            elif role == "tool":
                push(
                    "user",
                    [
                        {
                            "functionResponse": {
                                "name": safe_tool_name(message.get("name", "tool")),
                                "response": {"result": message["content"]},
                            }
                        }
                    ],
                )

        return "\n\n".join(system_parts), contents

    def _request(self, messages, tools, config):
        system, contents = self.convert_messages(messages)

        body = {
            "contents": contents,
            "generationConfig": {
                "temperature": config.temperature,
                "maxOutputTokens": config.max_tokens,
                "topP": config.top_p,
            },
        }

        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}

        if tools:
            body["tools"] = [
                {
                    "functionDeclarations": [
                        {
                            "name": safe_tool_name(spec["name"]),
                            "description": spec["description"],
                            "parameters": gemini_schema(spec["parameters"]),
                        }
                        for spec in tools
                    ]
                }
            ]

        # The key travels in a header, not the URL, so it cannot leak
        # into logs or error messages.
        headers = {"x-goog-api-key": self.api_key or "", "content-type": "application/json"}
        url = f"{self.base_url}/v1beta/models/{self.model_name}:generateContent"

        return url, headers, body

    def _parse(self, data) -> ToolTurn:
        candidates = data.get("candidates") or []

        if not candidates:
            feedback = data.get("promptFeedback") or {}
            raise BackendError(f"gemini: no candidates ({feedback.get('blockReason', 'empty')})")

        candidate = candidates[0]
        parts = (candidate.get("content") or {}).get("parts") or []
        text = []
        calls = []

        for index, part in enumerate(parts):
            if "text" in part and not part.get("thought"):
                text.append(part["text"])

            elif "functionCall" in part:
                call = part["functionCall"]
                calls.append(
                    ToolCall(f"gemini_{index}", call.get("name", ""), call.get("args") or {})
                )

        usage = data.get("usageMetadata") or {}

        return ToolTurn(
            text="".join(text),
            tool_calls=calls,
            finish_reason=candidate.get("finishReason"),
            prompt_tokens=usage.get("promptTokenCount"),
            completion_tokens=usage.get("candidatesTokenCount"),
            raw={"gemini_parts": parts} if calls else None,
        )


__all__ = [
    "AnthropicBackend",
    "BackendError",
    "GeminiBackend",
    "HttpBackend",
    "OpenAICompatBackend",
    "safe_tool_name",
]
