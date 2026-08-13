from dataclasses import dataclass


@dataclass(frozen=True)
class GenerationConfig:
    temperature: float = 0.7
    max_tokens: int = 512
    top_p: float = 0.9

    # Text sequences that end generation early, e.g. the markers a raw
    # completion prompt uses for turn boundaries. llama-cpp-python
    # defaults this to [], so without it a model that never predicts
    # its own EOS token in a given prompt format runs all the way to
    # max_tokens instead of stopping at the end of its turn.
    stop: tuple[str, ...] = ()

    # llama-cpp-python defaults repeat_penalty to 1.0, i.e. off. Small
    # models fall into repetition loops quickly without one; 1.1 is
    # llama.cpp's own long-standing default and a safe general value.
    repeat_penalty: float = 1.1

    def __post_init__(self):
        if self.temperature < 0:
            raise ValueError("temperature must be >= 0")

        if self.max_tokens <= 0:
            raise ValueError("max_tokens must be > 0")

        if not 0 < self.top_p <= 1:
            raise ValueError("top_p must be > 0 and <= 1")

        if self.repeat_penalty <= 0:
            raise ValueError("repeat_penalty must be > 0")

        if isinstance(self.stop, str):
            raise TypeError("stop must be a sequence of strings, not a single string")

        object.__setattr__(self, "stop", tuple(self.stop))