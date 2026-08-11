from dataclasses import dataclass


@dataclass(frozen=True)
class ModelResponse:
    text: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    finish_reason: str | None = None

    def __post_init__(self):
        if not isinstance(self.text, str):
            raise TypeError("Response text must be a string")