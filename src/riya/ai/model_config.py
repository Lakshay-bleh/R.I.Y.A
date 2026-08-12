from dataclasses import dataclass


@dataclass(frozen=True)
class ModelConfig:
    context_length: int = 2048
    gpu_layers: int = 0
    threads: int | None = None
    batch_size: int = 512

    def __post_init__(self) -> None:
        if self.context_length <= 0:
            raise ValueError("context_length must be > 0")

        if self.gpu_layers < -1:
            raise ValueError("gpu_layers must be >= -1 (-1 offloads all layers)")

        if self.threads is not None and self.threads <= 0:
            raise ValueError("threads must be > 0")

        if self.batch_size <= 0:
            raise ValueError("batch_size must be > 0")