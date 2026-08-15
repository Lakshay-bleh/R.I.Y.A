from collections.abc import Iterator

from .config import ModelConfig
from .context import ContextManager
from .conversation import Conversation
from .generation import GenerationConfig
from .manager import ModelManager
from .memory_integration import MemoryIntegration
from .tool_service import ToolService
from riya.tools.safety import is_dangerous


class ChatService:
    def __init__(
        self,
        manager: ModelManager,
        context: ContextManager | None = None,
        memory: MemoryIntegration | None = None,
        tools: ToolService | None = None,
        settings: ModelConfig | None = None,
        router=None,
        confirm=None,
    ):
        self.manager = manager
        self.conversation = Conversation()
        self.settings = settings
        self.context = context or ContextManager(
            max_tokens=settings.context_length if settings else 2048
        )
        self.memory = memory
        self.tools = tools
        self.router = router
        self.confirm = confirm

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

    def _maybe_route_tool_call(self, message: str) -> str | None:
        """Let the model decide to call a tool, gated by confirmation.

        Routing failure, an unrecognized tool, or invalid arguments all
        fail safe: this returns None, and the caller falls through to
        the normal conversational reply. See the design spec for why
        confirmation — not the router's own judgment — is the actual
        safety boundary:
        docs/superpowers/specs/2026-08-14-model-tool-calling-design.md
        """

        if self.router is None or self.tools is None:
            return None

        decision = self.router.route(message, self.tools.list_tools())

        if decision is None:
            return None

        tool = self.tools.get_tool(decision["tool"])

        if tool is None:
            return None

        arguments = decision.get("arguments", {})

        if not isinstance(arguments, dict):
            return None

        required = tool.input_schema.get("required", [])

        if any(key not in arguments for key in required):
            return None

        allowed_keys = set(tool.input_schema.get("properties", {}))

        if allowed_keys and not set(arguments) <= allowed_keys:
            return None

        safety = getattr(self.tools.api, "safety", None)

        permitted = (
            safety is None or safety.permissions.permits(tool)
        )

        # execute_tool(name, *args, **kwargs) binds its own first
        # parameter as "name" — a tool argument that happens to also
        # be called "name" (e.g. app.close's) would collide with it
        # as a keyword. Passing schema-ordered values positionally
        # sidesteps that clash for any tool, not just this one.
        ordered_keys = list(tool.input_schema.get("properties", {}))

        def _dispatch(call_arguments: dict):
            # Only a *contiguous* prefix of schema-ordered keys can be
            # passed positionally — once a key is missing, every key
            # after it (present or not) must go as a keyword, or its
            # value would shift into the wrong parameter slot.
            positional = []
            remaining = {}
            gap_seen = False

            for key in ordered_keys:
                if not gap_seen and key in call_arguments:
                    positional.append(call_arguments[key])
                else:
                    gap_seen = True

                    if key in call_arguments:
                        remaining[key] = call_arguments[key]

            for key, value in call_arguments.items():
                if key not in ordered_keys:
                    remaining[key] = value

            return self.tools.execute_tool(tool.name, *positional, **remaining)

        if permitted and is_dangerous(tool):
            if safety is None or self.confirm is None:
                return None

            if not safety.approvals.is_approved(tool.name):
                # app.close's blast radius isn't obvious from its name and
                # arguments alone (a substring match can hit far more
                # processes than the user expects), so this tool gets a
                # dry-run preview before confirmation. This is a narrow,
                # named special case for the one dangerous tool that
                # currently has this shape — a generic per-tool preview
                # mechanism belongs in a future pass if more tools need it.
                preview = None

                if tool.name == "app.close":
                    # The dry-run call still goes through the normal
                    # execute_tool() -> ToolExecutor -> SafetyPolicy.check()
                    # path (app.close is dangerous, so an unapproved call
                    # is denied outright — a dry run is no exception). A
                    # one-shot approval is granted just for this preview
                    # call and consumed by it; the real invocation below
                    # gets its own separate one-shot grant once the user
                    # actually confirms, so the preview never substitutes
                    # for real confirmation.
                    safety.approvals.approve(tool.name, once=True)
                    preview_result = _dispatch({**arguments, "dry_run": True})

                    if (
                        not preview_result.success
                        and safety.approvals.is_approved(tool.name)
                    ):
                        safety.approvals.revoke(tool.name)

                    if preview_result.success:
                        matched = preview_result.value.get("matched", [])
                        preview = (
                            f"will affect {len(matched)} process(es): "
                            + ", ".join(
                                f"{entry['name']} (pid {entry['pid']})"
                                for entry in matched
                            )
                        )

                if not self.confirm(tool, arguments, preview):
                    return (
                        f"Okay, I won't run {tool.name}."
                    )

                safety.approvals.approve(tool.name, once=True)

        try:
            result = _dispatch(arguments)
        except TypeError:
            # A schema-less tool (15 of 16 default tools) has no
            # input_schema properties to order arguments against, so
            # everything is passed as keywords — if the router's
            # argument name collides with the handler's own first
            # positional parameter (e.g. "name"), this raises before
            # ever reaching SafetyPolicy.check(), same as the failed-
            # result case below: any one-shot approval just granted
            # would otherwise leak into a later turn. Fail safe rather
            # than let it escape send()/stream().
            if safety is not None and safety.approvals.is_approved(tool.name):
                safety.approvals.revoke(tool.name)

            return None

        if (
            safety is not None
            and not result.success
            and safety.approvals.is_approved(tool.name)
        ):
            safety.approvals.revoke(tool.name)

        if not result.success:
            return f"I can't do that: {result.error}"

        return f"Done — {result.value}"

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

        route_response = self._maybe_route_tool_call(message)
        if route_response is not None:
            self.conversation.add_user(message)
            self.conversation.add_assistant(route_response)
            return route_response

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

        route_response = self._maybe_route_tool_call(message)
        if route_response is not None:
            self.conversation.add_user(message)
            self.conversation.add_assistant(route_response)
            yield route_response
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