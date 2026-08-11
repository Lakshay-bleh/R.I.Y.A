from collections.abc import Iterator

from .context import ContextManager
from .conversation import Conversation
from .generation import GenerationConfig
from .manager import ModelManager


class ChatService:
    def __init__(
        self,
        manager: ModelManager,
        context: ContextManager | None = None,
    ):
        self.manager = manager
        self.conversation = Conversation()
        self.context = context or ContextManager()

    def send(
        self,
        message: str,
        config: GenerationConfig | None = None,
    ) -> str:
        if not message.strip():
            raise ValueError("Message cannot be empty")

        self.conversation.add_user(message)

        prompt = self.context.trim(
            self.conversation.to_prompt()
        )

        response = self.manager.generate(
            prompt,
            config,
        )

        text = response.text

        self.conversation.add_assistant(text)

        return text

    def clear(self) -> None:
        self.conversation.clear()

    def stream(
        self,
        message: str,
        config: GenerationConfig | None = None,
    ) -> Iterator[str]:
        if not message.strip():
            raise ValueError("Message cannot be empty")

        self.conversation.add_user(message)

        prompt = self.context.trim(
            self.conversation.to_prompt()
        )

        chunks = self.manager.stream(
            prompt,
            config,
        )

        collected: list[str] = []

        for chunk in chunks:
            collected.append(chunk)
            yield chunk

        self.conversation.add_assistant(
            "".join(collected)
        )