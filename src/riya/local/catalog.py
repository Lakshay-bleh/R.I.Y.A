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


CHAT_2B = ModelSpec("chat", "qwen3.5:2b-q4_K_M", 2.7, "Qwen/Qwen2.5-1.5B-Instruct-GGUF", "qwen2.5-1.5b-instruct-q4_k_m.gguf")
CHAT_4B = ModelSpec("chat", "qwen3.5:4b-q4_K_M", 3.4, "Qwen/Qwen2.5-3B-Instruct-GGUF", "qwen2.5-3b-instruct-q4_k_m.gguf")
PLANNER_8B = ModelSpec("planner", "qwen3.5:8b", 6.0)
VISION = ModelSpec("vision", "moondream", 1.7)
EMBED = ModelSpec("embed", "nomic-embed-text", 0.3)


@dataclass
class Plan:
    chat: ModelSpec
    planner: ModelSpec | None
    vision: ModelSpec
    embed: ModelSpec

    def specs(self) -> list[ModelSpec]:
        return [s for s in (self.chat, self.planner, self.vision, self.embed) if s]

    def total_gb(self) -> float:
        return sum(s.size_gb for s in self.specs())


def plan_for(machine: Machine) -> Plan:
    """A chat/tool model, a small vision model and an embedding model.

    Small machines get one small model; machines with room get a faster
    small model for routing plus a bigger one for planning and checking.
    """

    tier = machine.tier

    if tier == "low":
        return Plan(CHAT_2B, None, VISION, EMBED)

    if tier == "mid":
        return Plan(CHAT_4B, None, VISION, EMBED)

    return Plan(CHAT_4B, PLANNER_8B, VISION, EMBED)
