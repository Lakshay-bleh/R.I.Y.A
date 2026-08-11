from dataclasses import dataclass


@dataclass(frozen=True)
class GenerationConfig:
    temperature: float = 0.7
    max_tokens: int = 512
    top_p: float = 0.9

    def __post_init__(self):
        if self.temperature < 0:
            raise ValueError("temperature must be >= 0")

        if self.max_tokens <= 0:
            raise ValueError("max_tokens must be > 0")

        if not 0 < self.top_p <= 1:
            raise ValueError("top_p must be > 0 and <= 1")