"""Finding the local models on this machine and choosing the best for each job.

Sources, all optional and all probed:
  * Ollama (native API, which also reports each model's capabilities)
  * OpenAI-compatible servers: LM Studio, llama.cpp server, vLLM, Jan, Kobold
  * GGUF files on disk (loaded in-process with llama-cpp-python)

Roles:
  brain   the main reasoning / tool-calling model
  vision  looks at screenshots (the brain itself, when it can see)
  fast    a small model for cheap background work
  embed   an embedding model that upgrades memory search

Choosing is hardware-aware: the best model is not the biggest one, it is the
biggest one that fits in memory and still answers at a usable speed.
"""

from __future__ import annotations

import math
import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path

# ----------------------------------------------------------------------
# data
# ----------------------------------------------------------------------


@dataclass
class LocalModel:
    id: str  # what the server is asked for, or the GGUF file stem
    kind: str  # ollama | openai | gguf
    endpoint: str  # server base URL, or the file path for gguf
    params_b: float | None = None  # total parameters, billions
    active_b: float | None = None  # active parameters (mixture-of-experts)
    size_mb: float | None = None
    quant: str = ""
    context: int | None = None
    tools: bool | None = None  # None = unknown
    vision: bool | None = None
    embedding: bool = False
    thinking: bool = False

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.id}"

    def label(self) -> str:
        size = f"{self.params_b:g}B" if self.params_b else "?B"

        return f"{self.id} ({self.kind}, {size}{', ' + self.quant if self.quant else ''})"


@dataclass
class Budget:
    ram_mb: float
    vram_mb: float = 0.0
    gpu: bool = False
    cores: int = 4

    @property
    def capacity_mb(self) -> float:
        """Memory a model may use without starving the rest of the machine."""

        return self.vram_mb * 0.9 if self.gpu else self.ram_mb * 0.65


def hardware_budget() -> Budget:
    import platform

    import psutil

    ram = psutil.virtual_memory().total / 1e6
    cores = psutil.cpu_count(logical=False) or os.cpu_count() or 4

    try:
        from riya.ai.hardware import detect_gpus

        gpus = detect_gpus()
    except Exception:
        gpus = []

    if gpus:
        return Budget(ram, sum(g["memory_mb"] for g in gpus), True, cores)

    # Apple Silicon: the GPU shares system memory.
    if platform.system() == "Darwin" and platform.machine() == "arm64":
        return Budget(ram, ram * 0.7, True, cores)

    return Budget(ram, 0.0, False, cores)


# ----------------------------------------------------------------------
# name heuristics (used where a server does not report capabilities)
# ----------------------------------------------------------------------

_TOOL_FAMILIES = re.compile(
    r"qwen3|qwen2\.?5|qwq|llama-?3\.[1-3]|llama-?4|mistral|mixtral|ministral|"
    r"devstral|magistral|command-r|hermes|functionary|granite|gpt-oss|"
    r"phi-?4-mini|phi-?4|firefunction|smollm3|nemotron|glm-?4|"
    r"gemma-?4|xlam|toolace|arch-function",
    re.I,
)
_VISION = re.compile(
    r"vl\b|[-_:]vl|vision|llava|minicpm-v|moondream|bakllava|pixtral|"
    r"internvl|gemma-?3(?!n)|gemma-?4|llama-?3\.2-vision|mistral-small-?3|"
    r"qwen2\.?5-?vl|qwen3-?vl|ui-tars|molmo|paligemma|smolvlm|granite-?3\.2-vision",
    re.I,
)
_EMBED = re.compile(
    r"embed|bge-|\bbge\b|e5-|gte-|minilm|arctic-embed|nomic-bert|colbert|rerank",
    re.I,
)
_SIZE = re.compile(r"(?<![a-z0-9.])(\d+(?:\.\d+)?)\s*([bm])(?![a-z])", re.I)
_ACTIVE = re.compile(r"a(\d+(?:\.\d+)?)b", re.I)
_QUANT = re.compile(r"(q\d(?:_[a-z0-9]+)*|iq\d(?:_[a-z0-9]+)*|f16|bf16|fp16|int4|int8|mxfp4)", re.I)


def parse_params(text: str) -> float | None:
    """'7.6B' / 'qwen3-8b-instruct' / '334M' -> billions."""

    found = _SIZE.search(text.replace("_", "-"))

    if not found:
        return None

    value = float(found.group(1))

    return value / 1000 if found.group(2).lower() == "m" else value


def infer(name: str) -> dict:
    """Best guess at a model's abilities from its name alone."""

    active = _ACTIVE.search(name)

    return {
        "params_b": parse_params(name),
        "active_b": float(active.group(1)) if active else None,
        "tools": True if _TOOL_FAMILIES.search(name) else None,
        "vision": True if _VISION.search(name) else None,
        "embedding": bool(_EMBED.search(name)),
    }


# ----------------------------------------------------------------------
# discovery
# ----------------------------------------------------------------------


def _get(url: str, timeout: float = 1.5):
    import requests

    response = requests.get(url, timeout=timeout)
    response.raise_for_status()

    return response.json()


def _post(url: str, body: dict, timeout: float = 4.0):
    import requests

    response = requests.post(url, json=body, timeout=timeout)
    response.raise_for_status()

    return response.json()


OLLAMA_DEFAULT = "http://127.0.0.1:11434"
OPENAI_DEFAULTS = [
    "http://127.0.0.1:1234",  # LM Studio
    "http://127.0.0.1:8080",  # llama.cpp server, LocalAI
    "http://127.0.0.1:8000",  # vLLM
    "http://127.0.0.1:1337",  # Jan
    "http://127.0.0.1:5001",  # KoboldCpp
]


def _ollama_host() -> str:
    host = os.environ.get("OLLAMA_HOST", "").strip()

    if not host:
        return OLLAMA_DEFAULT

    if not host.startswith("http"):
        host = "http://" + host

    return host.replace("0.0.0.0", "127.0.0.1").rstrip("/")


def discover_ollama(base: str) -> list[LocalModel]:
    base = base.rstrip("/")
    models = []

    for entry in _get(base + "/api/tags").get("models", []):
        name = entry.get("name") or entry.get("model")
        details = entry.get("details", {})
        guess = infer(name)
        model = LocalModel(
            id=name,
            kind="ollama",
            endpoint=base,
            params_b=parse_params(details.get("parameter_size", "")) or guess["params_b"],
            active_b=guess["active_b"],
            size_mb=(entry.get("size") or 0) / 1e6 or None,
            quant=details.get("quantization_level", ""),
            tools=guess["tools"],
            vision=guess["vision"],
            embedding=guess["embedding"],
        )

        try:
            info = _post(base + "/api/show", {"model": name})
        except Exception:
            info = {}

        capabilities = info.get("capabilities")

        if isinstance(capabilities, list):
            # Authoritative when present (newer Ollama).
            model.tools = "tools" in capabilities
            model.vision = "vision" in capabilities
            model.embedding = "embedding" in capabilities
            model.thinking = "thinking" in capabilities

        for key, value in (info.get("model_info") or {}).items():
            if key.endswith(".context_length") and isinstance(value, int):
                model.context = value

        models.append(model)

    return models


def discover_openai(base: str) -> list[LocalModel]:
    base = base.rstrip("/")
    models = []

    # LM Studio's own listing also tells chat, vision and embedding models apart.
    try:
        rich = _get(base + "/api/v0/models").get("data", [])
    except Exception:
        rich = []

    for entry in rich:
        guess = infer(entry["id"])
        kind = entry.get("type", "llm")
        models.append(LocalModel(
            id=entry["id"], kind="openai", endpoint=base,
            params_b=guess["params_b"], active_b=guess["active_b"],
            quant=entry.get("quantization", ""),
            context=entry.get("max_context_length"),
            tools=guess["tools"],
            vision=True if kind == "vlm" else guess["vision"],
            embedding=kind == "embeddings" or guess["embedding"],
        ))

    if models:
        return models

    for entry in _get(base + "/v1/models").get("data", []):
        name = entry["id"]
        guess = infer(Path(name).stem if "/" in name or name.endswith(".gguf") else name)
        models.append(LocalModel(
            id=name, kind="openai", endpoint=base,
            params_b=guess["params_b"], active_b=guess["active_b"],
            quant=(_QUANT.search(name) or [""])[0].upper() if _QUANT.search(name) else "",
            tools=guess["tools"], vision=guess["vision"], embedding=guess["embedding"],
        ))

    return models


def default_model_dirs() -> list[Path]:
    home = Path.home()
    from .settings import riya_home

    return [
        Path.cwd() / "models",
        riya_home() / "models",
        home / "models",
        home / ".cache/lm-studio/models",
        home / ".lmstudio/models",
        home / ".cache/huggingface/hub",
        home / ".local/share/nomic.ai/GPT4All",
        home / "jan/models",
        home / "AppData/Local/nomic.ai/GPT4All",
    ]


_SHARD = re.compile(r"-0*(\d+)-of-0*\d+\.gguf$", re.I)


def scan_gguf(directories) -> list[LocalModel]:
    found: dict[str, LocalModel] = {}

    for directory in directories:
        directory = Path(directory)

        if not directory.is_dir():
            continue

        try:
            candidates = list(directory.rglob("*.gguf"))
        except OSError:
            continue

        for path in candidates:
            name = path.name

            # mmproj files are vision adapters, not standalone models; only
            # the first shard of a split model is loadable.
            if "mmproj" in name.lower():
                continue

            shard = _SHARD.search(name)

            if shard and int(shard.group(1)) != 1:
                continue

            try:
                size = path.stat().st_size / 1e6
            except OSError:
                continue

            guess = infer(path.stem)
            quant = _QUANT.search(path.stem)
            found[str(path.resolve())] = LocalModel(
                id=path.stem, kind="gguf", endpoint=str(path.resolve()),
                params_b=guess["params_b"], active_b=guess["active_b"],
                size_mb=size, quant=quant.group(1).upper() if quant else "",
                tools=guess["tools"], vision=guess["vision"],
                embedding=guess["embedding"],
            )

    return list(found.values())


def discover(settings=None) -> list[LocalModel]:
    """Everything local that can be used. Probes run in parallel and fail quietly."""

    extra = list(getattr(settings, "servers", []) or [])
    dirs = default_model_dirs() + [Path(p).expanduser() for p in getattr(settings, "model_dirs", []) or []]
    results: list[list[LocalModel]] = []
    lock = threading.Lock()

    ollama_bases = []

    for base in [_ollama_host(), *extra]:
        if base not in ollama_bases:
            ollama_bases.append(base)

    def probe(base: str):
        # Anything answering /api/tags is Ollama; otherwise try the OpenAI shape.
        try:
            found = discover_ollama(base)
        except Exception:
            try:
                found = discover_openai(base)
            except Exception:
                return

        with lock:
            results.append(found)

    probes = list(ollama_bases) + [b for b in OPENAI_DEFAULTS if b not in ollama_bases]
    threads = [threading.Thread(target=probe, args=(b,), daemon=True) for b in probes]

    for t in threads:
        t.start()

    for t in threads:
        t.join(timeout=6)

    models = [m for group in results for m in group]
    seen = {m.key for m in models}

    # Running servers win over loading the same file ourselves.
    served = {re.sub(r"[^a-z0-9]", "", m.id.lower()) for m in models}

    for model in scan_gguf(dirs):
        if model.key in seen:
            continue

        if re.sub(r"[^a-z0-9]", "", model.id.lower()) in served:
            continue

        models.append(model)
        seen.add(model.key)

    return models


# ----------------------------------------------------------------------
# ranking
# ----------------------------------------------------------------------

_FAMILY_BONUS = [
    (r"qwen3-?vl", 18), (r"qwen3", 15), (r"gpt-oss", 14), (r"qwen2\.?5-?vl", 14), (r"qwen2\.?5", 12),
    (r"llama-?3\.[13]|llama-?3\.3|llama-?4", 10), (r"mistral-small|mistral-nemo|ministral|devstral", 8),
    (r"granite|hermes|functionary|xlam", 6), (r"phi-?4", 4), (r"gemma", 3), (r"glm-?4", 6),
]
_VISION_BONUS = [
    (r"qwen3-?vl", 20), (r"qwen2\.?5-?vl", 16), (r"ui-tars", 14), (r"minicpm-v", 8),
    (r"gemma-?[34]", 8), (r"llama-?3\.2-vision", 6), (r"pixtral|mistral-small-?3", 8),
    (r"internvl|molmo", 6), (r"llava", 0), (r"moondream|smolvlm", -12),
]
_EMBED_PREFERENCE = ["nomic-embed", "mxbai-embed", "bge-m3", "snowflake-arctic-embed", "bge-", "all-minilm", "embed"]


def _bonus(table, name: str) -> float:
    for pattern, value in table:
        if re.search(pattern, name, re.I):
            return value

    return 0.0


def need_mb(model: LocalModel, context: int = 8192) -> float:
    """Rough memory to run the model: weights plus a KV-cache allowance."""

    if model.size_mb:
        weights = model.size_mb
    else:
        weights = (model.params_b or 4) * 650  # ~Q4 bytes per parameter

    return weights * 1.1 + context * 0.12


def fits(model: LocalModel, budget: Budget) -> bool:
    if model.kind == "openai" and not model.size_mb and not model.params_b:
        return True  # a server already runs it; we cannot know the size

    return need_mb(model) <= budget.capacity_mb


def score_chat(model: LocalModel, budget: Budget) -> float:
    """Higher is better. Negative means 'only if nothing else exists'."""

    if model.embedding:
        return -1e9

    total = model.params_b or model.active_b or 4.0
    active = model.active_b or total
    score = 14 * math.log2(1 + total)

    if model.tools:
        score += 100
    elif model.tools is False:
        score -= 30  # still usable via schema-constrained decoding

    score += _bonus(_FAMILY_BONUS, model.id)

    if re.search(r"instruct|chat|-it\b", model.id, re.I):
        score += 3

    if re.search(r"\bbase\b|-base|text-", model.id, re.I):
        score -= 30

    if re.search(r"coder|code", model.id, re.I):
        score -= 10

    if model.vision and not re.search(r"qwen3-?vl|gemma-?[34]|qwen2\.?5-?vl", model.id, re.I):
        score -= 15  # vision-first models are rarely the best planners

    if not fits(model, budget):
        score -= 300
    elif budget.gpu and need_mb(model) > budget.vram_mb * 0.9:
        score -= 25  # spills into system RAM: slow
    if not budget.gpu:
        # Generation speed on CPU is memory-bound; past ~8B active parameters
        # an agent loop becomes painfully slow.
        score -= max(0.0, active - 8.0) * 6

    if model.kind == "gguf":
        score -= 2  # a running server is slightly preferred over loading a file

    return score


def score_vision(model: LocalModel, budget: Budget) -> float:
    if model.embedding or not model.vision:
        return -1e9

    score = 10 * math.log2(1 + (model.params_b or 4.0)) + _bonus(_VISION_BONUS, model.id)

    if not fits(model, budget):
        score -= 300

    return score


def score_fast(model: LocalModel, budget: Budget) -> float:
    if model.embedding or not model.tools or not fits(model, budget):
        return -1e9

    params = model.active_b or model.params_b or 4.0

    # Small in memory as well as in active parameters: it stays loaded
    # alongside the brain.
    if params > 6 or need_mb(model) > 6000:
        return -1e9

    return 60 + _bonus(_FAMILY_BONUS, model.id) - abs(params - 3.0) * 5


def score_embed(model: LocalModel, budget: Budget) -> float:
    if not model.embedding:
        return -1e9

    for rank, name in enumerate(_EMBED_PREFERENCE):
        if name in model.id.lower():
            return 100 - rank

    return 0.0


@dataclass
class Roles:
    brain: LocalModel | None = None
    vision: LocalModel | None = None
    fast: LocalModel | None = None
    embed: LocalModel | None = None
    notes: list[str] = field(default_factory=list)


def _find(models, wanted: str) -> LocalModel | None:
    wanted = wanted.lower()
    exact = [m for m in models if m.id.lower() == wanted]
    loose = [m for m in models if wanted in m.id.lower()]

    return (exact or loose or [None])[0]


def _best(models, scorer, budget):
    ranked = sorted(models, key=lambda m: scorer(m, budget), reverse=True)

    if ranked and scorer(ranked[0], budget) > -1e8:
        return ranked[0]

    return None


def choose_roles(models, budget: Budget, settings=None) -> Roles:
    roles = Roles()

    def override(name: str, role: str):
        if not name or name == "auto":
            return None

        model = _find(models, name)

        if model is None:
            roles.notes.append(f"{role}_model '{name}' is not installed; choosing automatically.")

        return model

    roles.brain = override(getattr(settings, "model", ""), "model") or _best(models, score_chat, budget)

    if roles.brain is not None and score_chat(roles.brain, budget) < -100:
        roles.notes.append(f"{roles.brain.id} is probably too large for this machine and will be slow.")

    # A vision-capable brain looks at screens itself: one model in memory.
    vision = override(getattr(settings, "vision_model", ""), "vision")

    if vision is None and roles.brain is not None and roles.brain.vision:
        roles.vision = roles.brain
    else:
        roles.vision = vision or _best(models, score_vision, budget)

    roles.fast = override(getattr(settings, "fast_model", ""), "fast") or _best(models, score_fast, budget) or roles.brain
    roles.embed = _best(models, score_embed, budget)

    return roles


# ----------------------------------------------------------------------
# advice when nothing is installed
# ----------------------------------------------------------------------

def recommend(budget: Budget) -> list[tuple[str, str, str]]:
    """(role, `ollama pull` name, why) for this hardware."""

    cap = budget.capacity_mb

    if cap >= 23000:
        brain, why = "qwen3:32b", "strongest tool-calling model that fits your memory"
    elif cap >= 11000:
        brain, why = "qwen3:14b", "strong tool-calling model for your memory"
    elif cap >= 6500:
        brain, why = "qwen3:8b", "best speed/quality balance for your hardware"
    elif cap >= 3500:
        brain, why = "qwen3:4b", "small enough for your memory"
    else:
        brain, why = "qwen3:1.7b", "the only size that fits; expect limited reasoning"

    if cap >= 9000:
        vision = "qwen2.5vl:7b"
    elif cap >= 4500:
        vision = "qwen2.5vl:3b"
    else:
        vision = "moondream"

    advice = [("brain", brain, why), ("vision", vision, "reads screenshots so RIYA can click what it sees")]

    if cap >= 11000:
        advice.append(("fast", "qwen3:4b", "quick model for background checks"))

    advice.append(("embed", "nomic-embed-text", "makes memory search understand meaning"))

    return advice
