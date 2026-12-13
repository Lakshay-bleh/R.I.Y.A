"""The table of local models RIYA knows how to use. This is data, not choices.

Nothing else in RIYA names a model: the router (riya.local.router) reads this table, looks at the
machine, and picks. To teach RIYA a new model, add a row here. Sizes are approximate downloads (GB);
`min_vram_gb` is what it needs to sit fully on the graphics card, `min_ram_gb` to run from memory.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

ROLES = ("instant", "light", "heavy", "vision", "code", "embed")

# The two small models that must both agree an action is what was asked (hands-free mode, riya.autonomy). Prefixes of installed names.
VERIFIERS = ("qwen3.5:2b", "qwen3.5:4b")


@dataclass(frozen=True)
class ModelInfo:
    name: str                 # the exact tag to pull
    roles: tuple[str, ...]
    params: float             # billions
    size_gb: float            # download / weights
    min_vram_gb: float
    min_ram_gb: float
    has_vision: bool = False
    context: int = 32768
    speed_note: str = ""
    priority: float | None = None   # overrides params when ranking (e.g. keep an embedder stable)
    gguf_repo: str = ""
    gguf_file: str = ""
    caveat: str = ""          # a plain warning shown when this model is forced onto too small a machine

    @property
    def score(self) -> float:
        return self.params if self.priority is None else self.priority

    @property
    def key(self) -> str:
        return model_key(self.name)


def model_key(name: str) -> str:
    """`qwen3.5:2b-q4_K_M` and `qwen3.5:2b` are the same model: drop the quantisation and ':latest'."""

    name = (name or "").strip().lower()
    base, _, tag = name.partition(":")
    tag = re.sub(r"-(q\d.*|fp16|f16|instruct.*|bf16)$", "", tag)

    return base if tag in ("", "latest") else f"{base}:{tag}"


def _m(name, roles, params, size, vram, ram, **kw) -> ModelInfo:
    return ModelInfo(name, tuple(roles.split()), params, size, vram, ram, **kw)


REGISTRY: tuple[ModelInfo, ...] = (
    # --- the Qwen 3.5 family (all read pictures) ---
    _m("qwen3.5:0.8b", "instant light", 0.8, 1.0, 1.8, 2.0, has_vision=True, speed_note="tiny: fast even on a plain processor"),
    _m("qwen3.5:2b-q4_K_M", "instant light", 2.0, 1.9, 2.8, 3.0, has_vision=True, speed_note="snappy on a 4 GB card",
       gguf_repo="Qwen/Qwen2.5-1.5B-Instruct-GGUF", gguf_file="qwen2.5-1.5b-instruct-q4_k_m.gguf"),
    _m("qwen3.5:4b-q4_K_M", "light heavy vision code", 4.0, 3.3, 3.9, 5.0, has_vision=True, speed_note="good all-rounder; reads screens well",
       gguf_repo="Qwen/Qwen2.5-3B-Instruct-GGUF", gguf_file="qwen2.5-3b-instruct-q4_k_m.gguf"),
    _m("qwen3.5:9b", "light heavy vision code", 9.0, 6.6, 7.5, 8.5, has_vision=True,
       speed_note="best quality for its size; preferred for hard work once the machine has room",
       caveat="On a graphics card this small it runs partly from memory: about 4 words a second and a long first load, so it suits background work and times when quality matters."),
    _m("qwen3.5:27b", "heavy vision code", 27.0, 17.0, 19.0, 24.0, has_vision=True, speed_note="needs a 24 GB card or a big-memory machine"),
    _m("qwen3.5:122b", "heavy vision code", 122.0, 81.0, 86.0, 96.0, has_vision=True, speed_note="workstation class"),
    # --- bigger families for machines that have room ---
    _m("qwen3:32b", "heavy", 32.0, 20.0, 22.0, 28.0, speed_note="strong reasoning on a 24 GB card"),
    _m("llama3.3:70b", "heavy", 70.0, 43.0, 46.0, 56.0, speed_note="big-model quality on a 48 GB+ card"),
    # --- pictures ---
    _m("moondream:latest", "vision", 1.8, 1.7, 2.4, 3.0, has_vision=True, context=2048, speed_note="very small; fallback for weak machines"),
    _m("llama3.2-vision:11b", "vision", 11.0, 7.8, 9.0, 11.0, has_vision=True),
    # --- code ---
    _m("qwen2.5-coder:1.5b", "code", 1.5, 1.0, 1.8, 2.5),
    _m("qwen2.5-coder:3b", "code", 3.0, 1.9, 2.8, 3.5),
    _m("qwen2.5-coder:7b", "code", 7.0, 4.7, 5.6, 7.0),
    _m("qwen2.5-coder:14b", "code", 14.0, 9.0, 10.0, 12.0),
    _m("qwen2.5-coder:32b", "code", 32.0, 20.0, 22.0, 28.0),
    # --- meaning search (kept stable: changing the embedder means re-indexing) ---
    _m("nomic-embed-text:latest", "embed", 0.14, 0.3, 0.6, 1.0, context=8192, priority=2.0, speed_note="runs on the processor"),
    _m("mxbai-embed-large:latest", "embed", 0.34, 0.7, 1.0, 1.5, context=512, priority=1.0),
)

# Speech-to-text sizes (faster-whisper). English-only variants exist for the first four.
STT = (
    {"name": "tiny", "min_vram_gb": 0.6, "min_ram_gb": 1.0, "english_only": "tiny.en"},
    {"name": "base", "min_vram_gb": 0.9, "min_ram_gb": 1.5, "english_only": "base.en"},
    {"name": "small", "min_vram_gb": 1.5, "min_ram_gb": 3.0, "english_only": "small.en"},
    {"name": "medium", "min_vram_gb": 3.5, "min_ram_gb": 6.0, "english_only": "medium.en"},
    {"name": "large-v3", "min_vram_gb": 6.5, "min_ram_gb": 10.0, "english_only": "large-v3"},
)


def find(name: str) -> ModelInfo | None:
    key = model_key(name)

    return next((m for m in REGISTRY if m.key == key), None)


def for_role(role: str) -> list[ModelInfo]:
    return [m for m in REGISTRY if role in m.roles]


def resolve_alias(text: str) -> str | None:
    """`9b` or `qwen3.5:9b` -> the registry tag. Matches a whole size ('9b') or a name; None if unknown."""

    text = (text or "").strip().lower()

    if not text:
        return None

    exact = find(text)

    if exact:
        return exact.name

    if re.fullmatch(r"\d+(\.\d+)?b", text):
        size = float(text[:-1])
        hits = [m for m in REGISTRY if m.params == size and "embed" not in m.roles and "code" not in m.roles[:1]]
        hits.sort(key=lambda m: ("heavy" not in m.roles, m.name))

        return hits[0].name if hits else None

    return None
