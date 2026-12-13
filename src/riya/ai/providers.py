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
import re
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


# Model families RIYA knows how to drive, best first. Anything else (a custom or
# project-specific tag someone made for another purpose) is only used when nothing
# known is installed, and never preferred.
KNOWN_FAMILIES = ("qwen3.5", "qwen3", "qwen2.5", "llama3", "gemma", "phi", "mistral", "deepseek", "smollm")


def _family_rank(name: str) -> int:
    lowered = name.lower()

    for rank, family in enumerate(KNOWN_FAMILIES):
        if lowered.startswith(family):
            return rank

    return len(KNOWN_FAMILIES)


def _pick_ollama_model(names: list[str]) -> str | None:
    usable = [name for name in names if "embed" not in name.lower() and "code" not in name.lower().split(":")[0]]
    usable = usable or [name for name in names if "embed" not in name.lower()]

    # stable: among equally known families the first installed one wins
    usable.sort(key=_family_rank)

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


NOT_CHAT = ("embed", "moondream", "llava", "-vl", "vision", "bge", "minilm")


def _chat_models(names: list[str]) -> list[str]:
    return [n for n in names if not any(tag in n.lower() for tag in NOT_CHAT)]


def pick_local_models(names: list[str], model=None, planner=None, small: bool = False, config=None, machine=None) -> tuple[str | None, str | None]:
    """Choose (fast/chat, planner) from installed Ollama models.

    A thin wrapper over the hardware-aware router (riya.local.router): `small` asks for the quick
    voice-sized model, otherwise the capable one. An explicit `model` always wins.
    """

    chat = _chat_models(names)

    if model:
        chosen = model
    else:
        try:
            from riya.local.router import choose

            chosen = choose("light" if small or planner in names else "heavy", chat, machine=machine, config=config).name

        except Exception:
            chosen = None

        # nothing fit the machine's budget: any installed chat model still beats none
        chosen = chosen or _pick_ollama_model(chat)

    return chosen, planner if planner in names else None


def resolve_backend(
    env=None,
    config=None,
    session=None,
    probe=probe_ollama,
    local_factory=None,
    fast: bool = False,
    cloud: bool | None = None,
    brain_factory=None,
    small: bool = False,
) -> BackendChoice:
    """Choose a backend: local first; cloud only when switched on.

    Order: (explicit local/ollama) -> cloud if enabled and a key exists ->
    running Ollama -> local GGUF. Offline mode never uses cloud.
    """

    from riya.local.policy import cloud_enabled, is_offline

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
    planner = _setting("planner_model", env, config)
    use_cloud = cloud_enabled(cloud, env)
    offline = is_offline(env)

    provider = (provider or "").lower() or None

    if provider == "auto":
        provider = None

    if provider == "local":
        return _local(local_factory, "chosen explicitly")

    if provider and provider != "ollama":
        provider = provider.lower()

        if offline:
            raise NoBackendError("RIYA is offline (RIYA_OFFLINE), so cloud provider '%s' is blocked." % provider)

        if not use_cloud and provider != "custom" and provider != "openai-compatible":
            raise NoBackendError(
                f"Cloud provider '{provider}' is off. RIYA runs locally unless you opt in: "
                "`config ai.cloud on` or `--cloud`."
            )

        key = env.get("RIYA_AI_API_KEY") or find_key(provider, env)

        if provider not in ("openai-compatible", "custom") and not key:
            raise NoBackendError(
                f"No API key for {provider}. Set {KEY_ENV[provider][0]} or run `riya brain key {provider}`."
            )

        backend = build_cloud(provider, key, model, base_url, session)

        return BackendChoice(backend, provider, backend.model_name or "", "chosen explicitly")

    if use_cloud and provider != "ollama":
        for name in CLOUD_ORDER:
            key = find_key(name, env)

            if not key:
                continue

            chosen = model
            if fast and name == "anthropic" and not chosen:
                chosen = ANTHROPIC_FAST_MODEL

            backend = build_cloud(name, key, chosen, base_url if name == "openai" else None, session)

            return BackendChoice(backend, name, backend.model_name or "", "cloud switched on")

    names = probe(session) if probe else None

    if names is not None:
        chosen, planner_name = pick_local_models(names, model, planner, small, config=config)

        if chosen:
            make = brain_factory or _default_brain
            brain = make(chosen)
            label = chosen

            if planner_name and planner_name != chosen:
                from riya.local.brain import TieredBrain

                brain = TieredBrain(brain, make(planner_name))
                label = f"{chosen} + {planner_name} (planner)"

            return BackendChoice(brain, "ollama", label, "local Ollama is running")

    return _local(local_factory, "no Ollama model found; using the local GGUF fallback")


def _default_brain(model: str):
    from riya.local.brain import OllamaBrain

    try:
        from riya.local.router import runtime

        return OllamaBrain(model, num_ctx=runtime(model, "heavy").num_ctx)

    except Exception:
        return OllamaBrain(model)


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
                "No local AI model is set up yet. Run:  riya setup local\n"
                "(it finds or installs Ollama and pulls a model that fits this machine; no account needed).\n"
                "Optional: cloud models, only if you want them: `config ai.cloud on` and set ANTHROPIC_API_KEY "
                "(or OPENAI_API_KEY, GROQ_API_KEY, OPENROUTER_API_KEY, GEMINI_API_KEY)."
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
