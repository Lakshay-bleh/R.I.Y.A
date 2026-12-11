"""Pick the model backend RIYA should think with.

Order (first that works wins):

1. An explicit choice: RIYA_AI_PROVIDER / config "ai_provider".
2. A cloud provider with a key: Anthropic, OpenAI, Groq, OpenRouter, Gemini
   (env var, or the RIYA secret store under "ai.<provider>").
3. A local Ollama server that is running.
4. A local GGUF model through llama.cpp (the offline fallback).

Keys are never read from or written to config.json.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from riya.ai.backends.cloud import (
    ANTHROPIC_DEFAULT_MODEL,
    ANTHROPIC_FAST_MODEL,
    GEMINI_DEFAULT_MODEL,
    AnthropicBackend,
    GeminiBackend,
    OpenAICompatBackend,
)

# provider -> (env vars holding the key, base url, default model)
OPENAI_STYLE = {
    "openai": (("OPENAI_API_KEY",), "https://api.openai.com/v1", "gpt-4o-mini"),
    "groq": (("GROQ_API_KEY",), "https://api.groq.com/openai/v1", "llama-3.3-70b-versatile"),
    "openrouter": (
        ("OPENROUTER_API_KEY",),
        "https://openrouter.ai/api/v1",
        "openrouter/auto",
    ),
}

CLOUD_ORDER = ("anthropic", "openai", "groq", "openrouter", "gemini")

KEY_ENV = {
    "anthropic": ("ANTHROPIC_API_KEY",),
    "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    **{name: spec[0] for name, spec in OPENAI_STYLE.items()},
}


class NoBackendError(RuntimeError):
    """Nothing usable to think with; the message says how to fix it."""


@dataclass
class BackendChoice:
    backend: object
    provider: str
    model: str
    reason: str

    @property
    def native_tools(self) -> bool:
        return getattr(self.backend, "supports_tools", False)

    def __str__(self) -> str:
        return f"{self.provider}:{self.model} ({self.reason})"


def ollama_base() -> str:
    host = os.environ.get("OLLAMA_HOST", "").strip()

    if host:
        if not host.startswith("http"):
            host = f"http://{host}"

        return host.rstrip("/")

    return "http://localhost:11434"


def probe_ollama(session=None, timeout: float = 1.0) -> list[str] | None:
    """Installed Ollama model names, or None when the server is not running."""

    try:
        if session is None:
            import requests as session  # module has .get

        response = session.get(f"{ollama_base()}/api/tags", timeout=timeout)

        if response.status_code != 200:
            return None

        return [item["name"] for item in response.json().get("models", [])]

    except Exception:
        return None


def _pick_ollama_model(names: list[str]) -> str | None:
    usable = [name for name in names if "embed" not in name.lower()]

    # A fast model keeps the agent loop snappy; code models are a poor fit.
    usable.sort(key=lambda n: (0 if "fast" in n.lower() else 2 if "code" in n.lower() else 1))

    return usable[0] if usable else None


def find_key(provider: str, env=None) -> str | None:
    env = os.environ if env is None else env

    for var in KEY_ENV.get(provider, ()):
        value = env.get(var)

        if value:
            return value

    try:
        from riya.connect.secrets import get_secret

        return get_secret(f"ai.{provider}")

    except Exception:
        return None


def build_cloud(provider: str, key: str | None, model: str | None, base_url=None, session=None):
    if provider == "anthropic":
        return AnthropicBackend(
            api_key=key, model=model or ANTHROPIC_DEFAULT_MODEL, base_url=base_url, session=session
        )

    if provider == "gemini":
        return GeminiBackend(
            api_key=key, model=model or GEMINI_DEFAULT_MODEL, base_url=base_url, session=session
        )

    if provider in OPENAI_STYLE:
        _, url, default_model = OPENAI_STYLE[provider]

        return OpenAICompatBackend(
            api_key=key, model=model or default_model, base_url=base_url or url, session=session
        )

    if provider == "ollama":
        return OpenAICompatBackend(
            api_key=key,
            model=model,
            base_url=base_url or f"{ollama_base()}/v1",
            session=session,
            # Local reasoning models otherwise spend minutes "thinking".
            extra_body={"reasoning_effort": "none"},
        )

    if provider in ("openai-compatible", "custom"):
        if not base_url:
            raise NoBackendError("RIYA_AI_BASE_URL is required for an OpenAI-compatible provider")

        return OpenAICompatBackend(api_key=key, model=model, base_url=base_url, session=session)

    raise NoBackendError(f"Unknown AI provider '{provider}'")


def _setting(name: str, env, config):
    return env.get(f"RIYA_{name.upper()}") or (config or {}).get(name.lower()) or None


def resolve_backend(
    env=None,
    config=None,
    session=None,
    probe=probe_ollama,
    local_factory=None,
    fast: bool = False,
) -> BackendChoice:
    """Choose a backend. fast=True prefers the cheap/fast model tier."""

    env = os.environ if env is None else env

    if config is None:
        try:
            from riya.core.config import config as core_config

            config = core_config

        except Exception:
            config = {}

    provider = _setting("ai_provider", env, config)
    model = _setting("ai_model", env, config)
    base_url = _setting("ai_base_url", env, config)

    if provider and provider != "auto":
        provider = provider.lower()

        if provider == "local":
            return _local(local_factory, "chosen explicitly")

        key = env.get("RIYA_AI_API_KEY") or find_key(provider, env)

        if provider == "ollama" and not model:
            names = probe(session) if probe else None
            model = _pick_ollama_model(names or [])

            if not model:
                raise NoBackendError(
                    "Ollama has no chat model installed. Try: ollama pull qwen3.5:4b"
                )

        if provider not in ("ollama", "openai-compatible", "custom") and not key:
            raise NoBackendError(
                f"No API key for {provider}. Set {KEY_ENV[provider][0]} or run "
                f"`riya ai key {provider}`."
            )

        backend = build_cloud(provider, key, model, base_url, session)

        return BackendChoice(backend, provider, backend.model_name or "", "chosen explicitly")

    for name in CLOUD_ORDER:
        key = find_key(name, env)

        if not key:
            continue

        chosen = model
        if fast and name == "anthropic" and not chosen:
            chosen = ANTHROPIC_FAST_MODEL

        backend = build_cloud(name, key, chosen, base_url if name == "openai" else None, session)

        return BackendChoice(backend, name, backend.model_name or "", "API key found")

    names = probe(session) if probe else None

    if names is not None:
        chosen = model or _pick_ollama_model(names)

        if chosen:
            backend = build_cloud("ollama", None, chosen, None, session)

            return BackendChoice(backend, "ollama", chosen, "local Ollama is running")

    return _local(local_factory, "no cloud key and no Ollama")


def _local(local_factory, why: str) -> BackendChoice:
    if local_factory is None:
        local_factory = _default_local

    backend, name = local_factory()

    return BackendChoice(backend, "local", name, why)


def _default_local():
    from riya.ai.api import get_manager, get_registry, get_storage

    manager = get_manager()
    registry = get_registry()
    storage = get_storage()

    for model in storage.list_models():
        if not registry.exists(model.name):
            registry.register(model)

    if manager.active_model is None:
        models = storage.list_models()

        if not models:
            raise NoBackendError(
                "No AI brain is set up. Pick one:\n"
                "  - set ANTHROPIC_API_KEY (or OPENAI_API_KEY, GROQ_API_KEY, "
                "OPENROUTER_API_KEY, GEMINI_API_KEY)\n"
                "  - start Ollama (https://ollama.com) and pull a model\n"
                "  - install a local model with `model download`"
            )

        manager.load(models[0].name)

    return manager.backend, manager.active_model.name


__all__ = [
    "BackendChoice",
    "NoBackendError",
    "build_cloud",
    "find_key",
    "probe_ollama",
    "resolve_backend",
]
