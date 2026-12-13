"""Pick the best installed local model for a job on THIS machine (or a forced hardware profile).

Same code, any hardware: a 4 GB laptop gets a 2-4 billion model, a 48 GB box gets a 70 billion one,
and a plain 4 GB PC gets the smallest. The choices come from the registry table plus the machine's
memory; nothing here names a model.

How it decides, per role (instant / light / heavy / vision / code / embed):
  1. Which models can run? On the graphics card, split between card and memory, or from memory only.
  2. How fast would each be? Measured (riya models benchmark) if known, otherwise estimated from
     memory bandwidth. Each role has a speed floor (a voice reply must be quick; background work can be slow).
  3. Take the most capable model that meets the floor. If none does, take the fastest that fits.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from riya.local import registry
from riya.local.hardware import Machine
from riya.local.registry import ModelInfo, model_key

TIERS = ("tiny", "small", "medium", "large", "xlarge")
PULL_CAP_GB = {"tiny": 1.5, "small": 7.0, "medium": 12.0, "large": 30.0, "xlarge": 90.0}
SPEED_FLOOR = {"instant": 60.0, "light": 40.0, "heavy": 6.0, "vision": 15.0, "code": 6.0, "embed": 0.0}  # tokens/second
BASE_CTX = {"instant": 2048, "light": 4096, "heavy": 8192, "vision": 4096, "code": 8192, "embed": 2048}
KNOWN_FAMILIES = ("qwen3.5", "qwen3", "qwen2.5", "llama3", "gemma", "phi", "mistral", "deepseek", "smollm")
NOT_CHAT = ("embed", "moondream", "llava", "-vl", "vision", "bge", "minilm")
ROLE_FALLBACK = {"heavy": "light", "code": "light", "instant": "light", "light": "instant"}  # when nothing carries the role
FORCEABLE = ("heavy",)  # the role `riya models use` overrides; others stay hardware-picked unless named


def tier_of(machine: Machine) -> str:
    budget = machine.vram_gb or (machine.ram_gb * 0.6 if machine.apple_silicon else 0)

    if budget >= 48 or machine.ram_gb >= 192:
        return "xlarge"

    if budget >= 20 or machine.ram_gb >= 64:
        return "large"

    if budget >= 7 or machine.ram_gb >= 24:
        return "medium"

    if budget >= 3 or machine.ram_gb >= 8:
        return "small"

    return "tiny"


def _gpu_budget(machine: Machine) -> float:
    if machine.vram_gb:
        return max(machine.vram_gb - 0.3, 0.0)

    return machine.ram_gb * 0.6 if machine.apple_silicon else 0.0


def _ram_budget(machine: Machine) -> float:
    return machine.ram_gb * 0.65


def _bandwidths(machine: Machine) -> tuple[float, float]:
    """(graphics, memory) bandwidth in GB/s, roughly: what limits how fast words come out."""

    v = machine.vram_gb

    if machine.apple_silicon:
        return 200.0, 200.0

    gpu = 0.0 if not v else 128.0 if v <= 4 else 250.0 if v <= 8 else 400.0 if v <= 16 else 700.0 if v <= 32 else 1000.0

    return gpu, 20.0


@dataclass
class Fit:
    mode: str            # gpu | split | cpu | tight | none
    gpu_fraction: float
    est_tps: float


def fit(info: ModelInfo, machine: Machine) -> Fit:
    gpu_bw, cpu_bw = _bandwidths(machine)
    budget = _gpu_budget(machine)
    size = max(info.size_gb, 0.05)

    if budget >= info.min_vram_gb and gpu_bw:
        return Fit("gpu", 1.0, gpu_bw / size)

    if budget >= 1.5 and gpu_bw and info.min_ram_gb <= _ram_budget(machine):
        f = max(min((budget - 0.6) / size, 1.0), 0.0)
        seconds = f * size / gpu_bw + (1 - f) * size / cpu_bw

        return Fit("split", f, 1.0 / seconds)

    if info.min_ram_gb <= _ram_budget(machine):
        return Fit("cpu", 0.0, cpu_bw / size)

    if info.min_ram_gb <= machine.ram_gb * 0.9:
        return Fit("tight", 0.0, cpu_bw / size * 0.5)

    return Fit("none", 0.0, 0.0)


# ---------------------------------------------------------------- installed models

def _params_from_name(name: str, size_gb: float) -> float:
    lowered = name.lower()
    m = re.search(r"(?<![\w.])(\d+(?:\.\d+)?)\s?([bm])\b", lowered.replace(":", " ").replace("-", " "))

    if m:
        value = float(m.group(1))

        return value / 1000 if m.group(2) == "m" else value

    return round(max(size_gb, 0.05) * 1.8, 2)


def _infer(name: str, size_gb: float) -> ModelInfo:
    """A model we have no row for (anyone's custom tag): guess role and needs from its name and size."""

    lowered = name.lower()
    params = _params_from_name(name, size_gb)
    size = size_gb or params / 1.8
    vision = any(t in lowered for t in ("moondream", "llava", "-vl", "vision"))

    if "embed" in lowered or "bge" in lowered or "minilm" in lowered:
        roles = ("embed",)
    elif vision:
        roles = ("vision",)
    elif "code" in lowered.split(":")[0]:
        roles = ("code",)
    else:
        roles = tuple(r for r, ok in (("instant", params <= 3), ("light", params <= 10), ("heavy", True)) if ok)

    return ModelInfo(name, roles, params, size, size + 0.9, size + 1.2, has_vision=vision, context=8192, priority=params * 0.5)


def _family_known(name: str) -> bool:
    return any(name.lower().startswith(f) for f in KNOWN_FAMILIES)


@dataclass
class Candidate:
    info: ModelInfo
    installed_name: str
    known: bool


def installed_candidates(names) -> list[Candidate]:
    out = []

    for item in names or []:
        name, size = (item["name"], item.get("size_gb", 0.0)) if isinstance(item, dict) else (item, 0.0)
        info = registry.find(name)
        known = info is not None or _family_known(name)

        if info is None:
            info = _infer(name, size)

            if _family_known(name):  # a known family at an unlisted size: rank it by size, not the unknown-model discount
                info = ModelInfo(name, info.roles, info.params, info.size_gb, info.min_vram_gb, info.min_ram_gb,
                                 info.has_vision, info.context)

        out.append(Candidate(info, name, known))

    return out


# ---------------------------------------------------------------- bench + force

def _fingerprint(machine: Machine) -> str:
    return f"{machine.os}|{machine.ram_gb:.0f}|{machine.vram_gb:.1f}|{machine.gpu_name}|{machine.profile}"


def load_bench() -> dict:
    import json

    try:
        from riya.paths import riya_home

        return json.loads((riya_home() / "bench.json").read_text(encoding="utf-8"))

    except Exception:
        return {}


def measured_tps(bench: dict, machine: Machine, name: str) -> float | None:
    if not bench or bench.get("machine") != _fingerprint(machine) or machine.profile:
        return None  # numbers from another machine (or a pretend one) say nothing about this one

    entry = (bench.get("models") or {}).get(model_key(name)) or (bench.get("models") or {}).get(name)

    return float(entry["tps"]) if entry and entry.get("tps") else None


def forced_model(role: str, env=None, config=None) -> str | None:
    """A model the owner chose by hand for this role, from RIYA_FORCE_MODEL[_ROLE], models.json or config."""

    env = os.environ if env is None else env
    config = config or {}

    if role not in FORCEABLE and not env.get(f"RIYA_FORCE_MODEL_{role.upper()}"):
        return None

    try:
        from riya.local.profiles import load_state

        state = load_state()

    except Exception:
        state = {}

    raw = (env.get(f"RIYA_FORCE_MODEL_{role.upper()}") or env.get("RIYA_FORCE_MODEL")
           or (state.get("force") or {}).get(role) or config.get(f"{role}_model") or config.get("force_model") or "")

    raw = (raw or "").strip()

    return (registry.resolve_alias(raw) or raw) or None


# ---------------------------------------------------------------- the pick

@dataclass
class Pick:
    role: str
    name: str | None                 # the installed model to use, or None
    mode: str = ""
    gpu_fraction: float = 0.0
    est_tps: float = 0.0
    tps_source: str = "estimated"
    num_gpu: int | None = None       # 0 = keep off the card; None = let Ollama decide
    num_ctx: int = 4096
    keep_alive: str = "10m"
    has_vision: bool = False
    forced: bool = False
    pull: str | None = None          # what to download when nothing installed fits
    note: str = ""
    tier: str = ""

    def options(self) -> dict:
        out = {"num_ctx": self.num_ctx}

        if self.num_gpu is not None:
            out["num_gpu"] = self.num_gpu

        return out


def _settings(role: str, info: ModelInfo, f: Fit, machine: Machine, tier: str) -> tuple[int | None, int, str]:
    ctx = BASE_CTX[role]
    spare = _gpu_budget(machine) - info.min_vram_gb

    if f.mode == "gpu" and spare >= 12:
        ctx *= 4
    elif f.mode == "gpu" and spare >= 4:
        ctx *= 2
    elif f.mode != "gpu":
        ctx = min(ctx, 4096)

    if tier == "tiny":
        ctx = min(ctx, 2048)

    ctx = max(min(ctx, info.context), 512)
    num_gpu = 0 if f.mode in ("cpu", "tight") or role == "embed" and tier in ("tiny", "small") else None
    alive = {"instant": "30m", "light": "30m", "embed": "30m"}.get(role, "5m" if tier in ("tiny", "small") else "20m")

    if tier == "tiny":
        alive = "2m" if role != "instant" else "10m"

    return num_gpu, ctx, alive


def _pick_from(role, cands, machine, bench, tier, only_known=None) -> tuple[Candidate, Fit, str] | None:
    pool = [c for c in cands if role in c.info.roles]

    if role == "vision":
        pool = [c for c in cands if c.info.has_vision and (role in c.info.roles or "vision" in c.info.roles or c.info.has_vision)]

    scored = []

    for c in pool:
        f = fit(c.info, machine)

        if f.mode == "none":
            continue

        tps, src = f.est_tps, "estimated"
        measured = measured_tps(bench, machine, c.installed_name)

        if measured:
            tps, src = measured, "measured"

        scored.append((c, f, tps, src))

    if not scored:
        return None

    for known_only in ((True, False) if only_known is None else (only_known,)):
        group = [s for s in scored if s[0].known or not known_only]

        if not group:
            continue

        comfortable = [s for s in group if s[1].mode != "tight"] or group
        quick = [s for s in comfortable if s[2] >= SPEED_FLOOR[role]]

        if quick:
            best = max(quick, key=lambda s: (s[0].info.score, s[2]))
        else:
            best = max(comfortable, key=lambda s: s[2])

        c, f, tps, src = best
        f.est_tps = tps

        return c, f, src

    return None


def choose(role: str, installed=None, machine: Machine | None = None, bench: dict | None = None,
           env=None, config=None, client=None) -> Pick:
    """The best installed model for `role` here. `installed` may be names or {'name','size_gb'} dicts."""

    if machine is None:
        from riya.local.profiles import effective_machine

        machine = effective_machine(env)

    if installed is None:
        installed = installed_models(client)

    tier = tier_of(machine)
    bench = load_bench() if bench is None else bench
    cands = installed_candidates(installed)
    force = forced_model(role, env, config)

    if force:
        hit = next((c for c in cands if model_key(c.installed_name) == model_key(force) or c.installed_name == force), None)

        if hit is not None:
            f = fit(hit.info, machine)
            note = hit.info.caveat if f.mode in ("split", "cpu", "tight") and hit.info.caveat else ""
            num_gpu, ctx, alive = _settings(role, hit.info, f, machine, tier)

            return Pick(role, hit.installed_name, f.mode, f.gpu_fraction, f.est_tps, "estimated", num_gpu, ctx, alive,
                        hit.info.has_vision, True, None, note or f"chosen by hand ({force})", tier)

        # forced but not installed: say how to get it, and still answer with the hardware pick meanwhile

        pull_note = f"You chose {force} but it is not installed. Run: ollama pull {force}"
        fallback = choose(role, installed, machine, bench, {**(env or os.environ), "RIYA_FORCE_MODEL": "", "RIYA_FORCE_MODEL_" + role.upper(): ""}, {}, client)
        fallback.pull, fallback.note = force, pull_note + (f"  (using {fallback.name} until then)" if fallback.name else "")

        return fallback

    got = None

    for known in (True, False):  # models we know first (role, then its stand-in), custom tags only as a last resort
        for r in (role, ROLE_FALLBACK.get(role)):
            got = got or (r and _pick_from(r, cands, machine, bench, tier, known))

    if got is None:
        rec = recommend(role, machine, installed)

        return Pick(role, None, tier=tier, pull=rec.name if rec else None,
                    note=(f"No installed model fits this machine for '{role}'. Best to download: {rec.name} (~{rec.size_gb:.1f} GB)."
                          if rec else f"No known model fits this machine for '{role}'."))

    c, f, src = got
    num_gpu, ctx, alive = _settings(role, c.info, f, machine, tier)
    notes = {"gpu": "fits on the graphics card", "split": f"part on the card ({f.gpu_fraction:.0%}), rest in memory",
             "cpu": "runs from memory", "tight": "tight on memory: may be slow"}
    note = notes.get(f.mode, "")

    if f.est_tps < SPEED_FLOOR[role]:
        note += f"; slower than ideal (~{f.est_tps:.0f} words/s)"

    pull = None

    if f.mode == "tight":
        rec = recommend(role, machine, installed)

        if rec and not any(model_key(c2.installed_name) == rec.key for c2 in cands):
            pull = rec.name
            note += f"; a smaller one would suit this machine better: {rec.name}"

    return Pick(role, c.installed_name, f.mode, f.gpu_fraction, f.est_tps, src, num_gpu, ctx, alive, c.info.has_vision, False, pull, note, tier)


def runtime(name: str, role: str = "heavy", machine: Machine | None = None) -> Pick:
    """Run settings (context size, card use, keep-alive) for one specific model on this machine."""

    if machine is None:
        from riya.local.profiles import effective_machine

        machine = effective_machine()

    cand = installed_candidates([name])[0]
    f = fit(cand.info, machine)
    num_gpu, ctx, alive = _settings(role if role in BASE_CTX else "heavy", cand.info, f, machine, tier_of(machine))

    return Pick(role, name, f.mode, f.gpu_fraction, f.est_tps, "estimated", num_gpu, ctx, alive, cand.info.has_vision, tier=tier_of(machine))


def recommend(role: str, machine: Machine | None = None, installed=()) -> ModelInfo | None:
    """The best model in the table for this role and machine, within the download cap for its tier."""

    if machine is None:
        from riya.local.profiles import effective_machine

        machine = effective_machine()

    tier = tier_of(machine)
    cap = PULL_CAP_GB[tier]

    if machine.disk_gb:
        cap = min(cap, machine.disk_gb * 0.25)

    pool = [m for m in (registry.REGISTRY if role == "vision" else registry.for_role(role))
            if m.size_gb <= cap and (m.has_vision or role != "vision")]

    if not pool and role != "vision" and role in ROLE_FALLBACK:
        pool = [m for m in registry.for_role(ROLE_FALLBACK[role]) if m.size_gb <= cap]
    if not pool:  # nothing within the cap: the smallest there is (graceful, never nothing)
        every = [m for m in registry.REGISTRY if (m.has_vision if role == "vision" else role in m.roles)]
        pool = [min(every, key=lambda m: m.size_gb)] if every else []

    ok = [(m, fit(m, machine)) for m in pool]
    ok = [(m, f) for m, f in ok if f.mode not in ("none", "tight")]

    if not ok:
        return min(pool, key=lambda m: m.size_gb) if pool else None

    quick = [(m, f) for m, f in ok if f.est_tps >= SPEED_FLOOR[role]] or [max(ok, key=lambda p: p[1].est_tps)]

    return max(quick, key=lambda p: (p[0].score, p[1].est_tps))[0]


def route_all(machine: Machine | None = None, installed=None, bench=None, env=None, config=None, client=None) -> dict[str, Pick]:
    if machine is None:
        from riya.local.profiles import effective_machine

        machine = effective_machine(env)

    if installed is None:
        installed = installed_models(client)

    return {r: choose(r, installed, machine, bench, env, config, client) for r in registry.ROLES}


def installed_models(client=None) -> list[dict]:
    try:
        from riya.local.ollama import OllamaClient

        return (client or OllamaClient()).models()

    except Exception:
        return []


def pick_name(role: str, names, machine: Machine | None = None, **kw) -> str | None:
    """Just the model name (None if nothing installed fits). The callers' one-liner."""

    return choose(role, names, machine, **kw).name


# ---------------------------------------------------------------- speech-to-text

def stt_model(machine: Machine | None = None, english_only: bool = False) -> str:
    """The speech model size that suits this machine: the biggest that leaves the graphics card room
    for the chat model, or a small one on the processor."""

    if machine is None:
        from riya.local.profiles import effective_machine

        machine = effective_machine()

    gpu = _gpu_budget(machine) * 0.5 if machine.vram_gb or machine.apple_silicon else 0.0
    best = registry.STT[0]

    for entry in registry.STT:
        if gpu and entry["min_vram_gb"] <= gpu:
            best = entry

    if not gpu:  # processor only: quick matters more than size; base unless the machine is roomy
        best = registry.STT[1]

        if machine.ram_gb >= 16 and machine.cpu_count >= 8:
            best = registry.STT[2]

    return best["english_only"] if english_only else best["name"]
