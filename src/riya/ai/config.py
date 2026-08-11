from dataclasses import dataclass


@dataclass
class ModelConfig:
    temperature: float = 0.7
    max_tokens: int = 512
    context_length: int = 4096
    top_p: float = 0.9
    streaming: bool = True
    