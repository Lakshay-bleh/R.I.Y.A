from dataclasses import dataclass


@dataclass(frozen=True)
class Prompt:
    text: str

    def __post_init__(self):
        if not isinstance(self.text, str):
            raise TypeError("Prompt text must be a string")

        if not self.text.strip():
            raise ValueError("Prompt cannot be empty")

    def __str__(self) -> str:
        return self.text


class PromptBuilder:
    def __init__(self):
        self._system: str | None = None
        self._user: str | None = None

    def system(self, text: str) -> "PromptBuilder":
        if not isinstance(text, str):
            raise TypeError("System prompt must be a string")

        if not text.strip():
            raise ValueError("System prompt cannot be empty")

        self._system = text.strip()
        return self

    def user(self, text: str) -> "PromptBuilder":
        if not isinstance(text, str):
            raise TypeError("User prompt must be a string")

        if not text.strip():
            raise ValueError("User prompt cannot be empty")

        self._user = text.strip()
        return self

    def build(self) -> Prompt:
        if self._user is None:
            raise ValueError("User prompt is required")

        parts = []

        if self._system is not None:
            parts.append(f"System: {self._system}")

        parts.append(f"User: {self._user}")
        parts.append("Assistant:")

        return Prompt("\n".join(parts))