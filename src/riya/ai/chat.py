from collections.abc import Iterator

from .config import ModelConfig
from .context import ContextManager
from .conversation import Conversation
from .generation import GenerationConfig
from .manager import ModelManager
from .memory_integration import MemoryIntegration
from .tool_service import ToolService


class ChatService:
    def __init__(
        self,
        manager: ModelManager,
        context: ContextManager | None = None,
        memory: MemoryIntegration | None = None,
        tools: ToolService | None = None,
        settings: ModelConfig | None = None,
    ):
        self.manager = manager
        self.conversation = Conversation()
        self.settings = settings
        self.context = context or ContextManager(
            max_tokens=settings.context_length if settings else 2048
        )
        self.memory = memory
        self.tools = tools

    def _default_generation_config(self) -> GenerationConfig:
        if self.settings is None:
            return GenerationConfig()

        return GenerationConfig(
            temperature=self.settings.temperature,
            max_tokens=self.settings.max_tokens,
            top_p=self.settings.top_p,
        )

    def set_system_prompt(self, prompt: str) -> None:
        if not prompt.strip():
            raise ValueError("System prompt cannot be empty")

        self.conversation.add_system(prompt)

    def remember(self, value: str, importance: int = 1, tags: list[str] | None = None):
        if self.memory is None:
            raise RuntimeError("Memory integration is not enabled")

        return self.memory.remember(
            value,
            importance=importance,
            tags=tags,
        )

    def _build_messages(self, latest_message: str) -> list[dict]:
        """Build the message list sent to the model.

        Recalled memories are injected as their own system message
        rather than appended into the conversation text: the model's
        chat template renders roles itself, so folding memory into a
        user or assistant turn would misrepresent who "said" it.
        """

        messages = self.conversation.to_messages()

        if self.memory is not None:
            memories = self.memory.recall(latest_message, limit=3)

            if memories:
                notes = "\n".join(f"- {memory}" for memory in memories)

                # Insert after any existing system message(s) so a
                # persona/instruction prompt still comes first.
                insert_at = 0

                while (
                    insert_at < len(messages)
                    and messages[insert_at]["role"] == "system"
                ):
                    insert_at += 1

                messages.insert(
                    insert_at,
                    {
                        "role": "system",
                        "content": f"Relevant memories:\n{notes}",
                    },
                )

        return self.context.trim_messages(messages)

    def _maybe_run_tool(self, message: str) -> str | None:
        if self.tools is None:
            return None

        if not message.startswith("!tool "):
            return None

        parts = message.split()

        if len(parts) < 2:
            raise ValueError("Tool invocation requires a tool name.")

        tool_name = parts[1]
        args = parts[2:]

        result = self.tools.execute_tool(tool_name, *args)

        if not result.success:
            raise RuntimeError(result.error or "Tool execution failed.")

        return str(result.value)

    def _maybe_remember(self, message: str) -> str | None:
        if self.memory is None:
            return None

        lowered = message.lower()

        if lowered.startswith("remember that "):
            value = message[len("remember that "):].strip()
        elif lowered.startswith("remember:"):
            value = message[len("remember:"):].strip()
        else:
            return None

        if not value:
            raise ValueError("Nothing to remember.")

        self.memory.remember(value)

        return f"Got it, I'll remember that {value}"

    def send(
        self,
        message: str,
        config: GenerationConfig | None = None,
    ) -> str:
        if not message.strip():
            raise ValueError("Message cannot be empty")

        tool_response = self._maybe_run_tool(message)
        if tool_response is not None:
            self.conversation.add_user(message)
            self.conversation.add_assistant(tool_response)
            return tool_response

        remember_response = self._maybe_remember(message)
        if remember_response is not None:
            self.conversation.add_user(message)
            self.conversation.add_assistant(remember_response)
            return remember_response

        self.conversation.add_user(message)
        messages = self._build_messages(message)

        response = self.manager.chat(
            messages,
            config or self._default_generation_config(),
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

        tool_response = self._maybe_run_tool(message)
        if tool_response is not None:
            self.conversation.add_user(message)
            self.conversation.add_assistant(tool_response)
            yield tool_response
            return

        remember_response = self._maybe_remember(message)
        if remember_response is not None:
            self.conversation.add_user(message)
            self.conversation.add_assistant(remember_response)
            yield remember_response
            return

        self.conversation.add_user(message)
        messages = self._build_messages(message)

        chunks = self.manager.stream_chat(
            messages,
            config or self._default_generation_config(),
        )

        collected: list[str] = []

        for chunk in chunks:
            collected.append(chunk)
            yield chunk

        self.conversation.add_assistant("".join(collected))

    def execute_tool(self, name: str, *args, **kwargs) -> str:
        if self.tools is None:
            raise RuntimeError("No tool service available")

        result = self.tools.execute_tool(name, *args, **kwargs)

        if not result.success:
            raise RuntimeError(result.error or "Tool execution failed.")

        output = str(result.value)
        self.conversation.add_assistant(output)

        return output