"""Talking to local model runtimes.

Three transports share one small interface:

  OllamaTransport   Ollama's native API (supports tools, images, context size)
  OpenAITransport   anything speaking /v1/chat/completions: LM Studio,
                    llama.cpp server, vLLM, Jan, KoboldCpp, LocalAI
  GGUFTransport     a .gguf file loaded in-process with llama-cpp-python

Everything runs on this machine; nothing here talks to the internet.
"""

from __future__ import annotations

import json
import os
import re
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from .models import LocalModel


class TransportError(RuntimeError):
    pass


class ToolsUnsupported(TransportError):
    """The model or server cannot do native tool calling."""


@dataclass
class Reply:
    text: str = ""
    tool_calls: list[dict] = field(default_factory=list)  # {"name", "arguments"}
    thinking: str = ""


_THINK = re.compile(r"<think>.*?</think>", re.S)


def strip_thinking(text: str) -> str:
    text = _THINK.sub("", text)

    # An unterminated block means the reply was cut off mid-thought.
    return text.split("<think>")[0].strip() if "<think>" in text else text.strip()


def _post(url: str, body: dict, timeout: float):
    import requests

    try:
        response = requests.post(url, json=body, timeout=timeout)
    except requests.exceptions.ConnectionError as error:
        raise TransportError(f"Could not reach the model server at {url}: {error}")
    except requests.exceptions.Timeout:
        raise TransportError(
            f"The model took longer than {int(timeout)}s to answer. "
            "A smaller model (jarvis config model ...) will be faster."
        )

    if response.status_code >= 400:
        detail = response.text[:300]

        if "tool" in detail.lower() and (
            "support" in detail.lower() or "template" in detail.lower()
        ):
            raise ToolsUnsupported(detail)

        raise TransportError(f"Model server error {response.status_code}: {detail}")

    return response.json()


class Transport(ABC):
    native_tools = False

    @abstractmethod
    def chat(
        self,
        model: LocalModel,
        messages: list[dict],
        *,
        tools: list[dict] | None = None,
        schema: dict | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1024,
        num_ctx: int = 8192,
        think: bool = False,
        timeout: float = 900,
    ) -> Reply:
        raise NotImplementedError

    def embed(self, model: LocalModel, texts: list[str]) -> list[list[float]]:
        raise TransportError("This runtime cannot make embeddings.")


# ----------------------------------------------------------------------
# Ollama
# ----------------------------------------------------------------------

class OllamaTransport(Transport):
    native_tools = True

    def __init__(self, base: str):
        self.base = base.rstrip("/")

    def chat(self, model, messages, *, tools=None, schema=None, temperature=0.2,
             max_tokens=1024, num_ctx=8192, think=False, timeout=900) -> Reply:
        body = {
            "model": model.id,
            "messages": messages,
            "stream": False,
            "keep_alive": "30m",
            "options": {
                "temperature": temperature,
                "num_ctx": num_ctx,
                "num_predict": max_tokens,
            },
        }

        if tools:
            body["tools"] = [{"type": "function", "function": t} for t in tools]

        if schema:
            body["format"] = schema

        if model.thinking:
            body["think"] = bool(think)

        data = _post(self.base + "/api/chat", body, timeout)
        message = data.get("message") or {}
        calls = []

        for call in message.get("tool_calls") or []:
            function = call.get("function", {})
            arguments = function.get("arguments", {})

            if isinstance(arguments, str):
                arguments = _loads(arguments)

            calls.append({"name": function.get("name", ""), "arguments": arguments})

        return Reply(
            text=message.get("content") or "",
            tool_calls=calls,
            thinking=message.get("thinking") or "",
        )

    def embed(self, model, texts):
        data = _post(self.base + "/api/embed", {"model": model.id, "input": texts}, 120)

        return data["embeddings"]


def ollama_pull(base: str, name: str, progress=None) -> None:
    """Download a model through the local Ollama server (streams progress)."""

    import requests

    with requests.post(
        base.rstrip("/") + "/api/pull", json={"name": name, "stream": True},
        stream=True, timeout=(5, None),
    ) as response:
        response.raise_for_status()

        for line in response.iter_lines():
            if not line:
                continue

            event = json.loads(line)

            if "error" in event:
                raise TransportError(event["error"])

            if progress:
                progress(event.get("status", ""), event.get("completed"), event.get("total"))


# ----------------------------------------------------------------------
# OpenAI-compatible servers
# ----------------------------------------------------------------------

def _loads(text) -> dict:
    if isinstance(text, dict):
        return text

    try:
        value = json.loads(text or "{}")
    except ValueError:
        return {}

    return value if isinstance(value, dict) else {}


class OpenAITransport(Transport):
    native_tools = True

    def __init__(self, base: str):
        self.base = base.rstrip("/")

    def chat(self, model, messages, *, tools=None, schema=None, temperature=0.2,
             max_tokens=1024, num_ctx=8192, think=False, timeout=900) -> Reply:
        body = {
            "model": model.id,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }

        if tools:
            body["tools"] = [{"type": "function", "function": t} for t in tools]

        url = self.base + "/v1/chat/completions"

        if schema:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "action", "schema": schema, "strict": True},
            }

            try:
                data = _post(url, body, timeout)
            except ToolsUnsupported:
                raise
            except TransportError:
                # llama.cpp-style servers take the schema in json_object form.
                body["response_format"] = {"type": "json_object", "schema": schema}
                data = _post(url, body, timeout)
        else:
            data = _post(url, body, timeout)

        message = data["choices"][0]["message"]
        calls = []

        for call in message.get("tool_calls") or []:
            function = call.get("function", {})
            calls.append({
                "name": function.get("name", ""),
                "arguments": _loads(function.get("arguments")),
            })

        return Reply(
            text=message.get("content") or "",
            tool_calls=calls,
            thinking=message.get("reasoning_content") or "",
        )

    def embed(self, model, texts):
        data = _post(self.base + "/v1/embeddings", {"model": model.id, "input": texts}, 120)

        return [item["embedding"] for item in data["data"]]


# ----------------------------------------------------------------------
# in-process GGUF
# ----------------------------------------------------------------------

class GGUFTransport(Transport):
    """Loads a .gguf file directly with llama-cpp-python.

    No native tool calling (that depends on the file's chat template), so the
    brain uses schema-constrained decoding, which works with any model.
    """

    native_tools = False
    _models: dict = {}
    _lock = threading.Lock()

    def __init__(self, gpu: bool = False, threads: int | None = None):
        self.gpu = gpu
        self.threads = threads or max(1, (os.cpu_count() or 4) // 2)

    def _load(self, path: str, num_ctx: int):
        key = (path, num_ctx)

        if key not in self._models:
            try:
                from llama_cpp import Llama
            except ImportError:
                raise TransportError("GGUF files need llama-cpp-python: pip install llama-cpp-python")

            self._models.clear()  # one model resident at a time
            self._models[key] = Llama(
                model_path=path,
                n_ctx=num_ctx,
                n_gpu_layers=-1 if self.gpu else 0,
                n_threads=self.threads,
                verbose=False,
            )

        return self._models[key]

    def chat(self, model, messages, *, tools=None, schema=None, temperature=0.2,
             max_tokens=1024, num_ctx=8192, think=False, timeout=900) -> Reply:
        # llama.cpp is not re-entrant: one generation at a time.
        with self._lock:
            llm = self._load(model.endpoint, num_ctx)
            options = {}

            if schema:
                options["response_format"] = {"type": "json_object", "schema": schema}

            out = llm.create_chat_completion(
                messages=messages, temperature=temperature, max_tokens=max_tokens, **options
            )

        return Reply(text=out["choices"][0]["message"].get("content") or "")


# ----------------------------------------------------------------------

_cache: dict[tuple, Transport] = {}


def transport_for(model: LocalModel, settings=None) -> Transport:
    key = (model.kind, model.endpoint if model.kind != "gguf" else "")

    if key not in _cache:
        if model.kind == "ollama":
            _cache[key] = OllamaTransport(model.endpoint)
        elif model.kind == "openai":
            _cache[key] = OpenAITransport(model.endpoint)
        else:
            from riya.ai.hardware import has_gpu

            _cache[key] = GGUFTransport(gpu=has_gpu())

    return _cache[key]
