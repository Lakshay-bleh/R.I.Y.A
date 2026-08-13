from dataclasses import dataclass, field
from typing import Literal


Role = Literal["system", "user", "assistant"]


@dataclass
class Message:
    role: Role
    content: str


@dataclass
class Conversation:
    messages: list[Message] = field(default_factory=list)
    system_prompt: str | None = None

    def add(self, role: Role, content: str) -> Message:
        message = Message(
            role=role,
            content=content,
        )

        self.messages.append(message)

        return message

    def add_user(self, content: str) -> Message:
        return self.add("user", content)

    def add_assistant(self, content: str) -> Message:
        return self.add("assistant", content)

    def add_system(self, content: str) -> Message:
        self.system_prompt = content
        return self.add("system", content)

    def clear(self) -> None:
        system = self.system_prompt

        self.messages.clear()

        if system:
            self.add("system", system)

    def __len__(self) -> int:
        return len(self.messages)

    def to_messages(self) -> list[dict]:
        """Return this conversation as role/content dicts.

        This is what a chat-template-aware backend wants: the model's
        own template (embedded in the GGUF) decides how roles and
        turn boundaries are rendered, instead of RIYA guessing at a
        text format the model was never trained on.
        """

        return [
            {"role": message.role, "content": message.content}
            for message in self.messages
        ]

    def to_prompt(self) -> str:
        parts = []

        for message in self.messages:
            if message.role == "system":
                parts.append(f"System: {message.content}")

            elif message.role == "user":
                parts.append(f"User: {message.content}")

            elif message.role == "assistant":
                parts.append(f"Assistant: {message.content}")

        return "\n".join(parts)