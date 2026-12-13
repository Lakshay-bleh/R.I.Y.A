"""Which local models suit which machine. Sizes are approximate downloads."""

from __future__ import annotations

from dataclasses import dataclass

from riya.local.hardware import Machine


@dataclass(frozen=True)
class ModelSpec:
    role: str  # chat | planner | vision | embed
    ollama: str
    size_gb: float
    gguf_repo: str = ""
    gguf_file: str = ""

    def label(self) -> str:
        return f"{self.role:<8} {self.ollama:<26} ~{self.size_gb:.1f} GB"


def spec_for(role: str, info) -> ModelSpec:
    """A download line for a registry row (the names live only in riya.local.registry)."""

    return ModelSpec(role, info.name, info.size_gb, info.gguf_repo, info.gguf_file)


@dataclass
class Plan:
    chat: ModelSpec
    planner: ModelSpec | None
    vision: ModelSpec
    embed: ModelSpec

    def specs(self) -> list[ModelSpec]:
        seen, out = set(), []

        for spec in (self.chat, self.planner, self.vision, self.embed):
            if spec and spec.ollama not in seen:  # one model can serve two jobs: download it once
                seen.add(spec.ollama)
                out.append(spec)

        return out

    def total_gb(self) -> float:
        return sum(s.size_gb for s in self.specs())


def plan_for(machine: Machine) -> Plan:
    """A chat model, a bigger model for hard work when it differs, a vision model and an embedder,
    all chosen by the router for this machine's memory. The same code gives a 2B on a small laptop
    and a much larger model on a big machine."""

    from riya.local.router import recommend

    light = recommend("light", machine)
    heavy = recommend("heavy", machine)
    vision = recommend("vision", machine)
    embed = recommend("embed", machine)
    planner = heavy if heavy and light and heavy.key != light.key and heavy.params > light.params else None

    return Plan(spec_for("chat", light), spec_for("planner", planner) if planner else None, spec_for("vision", vision), spec_for("embed", embed))
