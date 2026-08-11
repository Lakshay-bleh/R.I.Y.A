from dataclasses import dataclass


@dataclass
class ContextManager:
    max_characters: int = 12000

    def __post_init__(self) -> None:
        if self.max_characters <= 0:
            raise ValueError("max_characters must be > 0")

    def trim(self, prompt: str) -> str:
        if len(prompt) <= self.max_characters:
            return prompt

        return prompt[-self.max_characters:]