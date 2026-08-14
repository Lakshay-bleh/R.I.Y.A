# Turning a chat message into a tool decision, or None.
#
# The model's own judgment about WHETHER to call a tool is not reliable
# at this size (verified live: asked to route "How are you?" against a
# close_application tool, the model chose it anyway). Grammar-constrained
# decoding only fixes the JSON's syntax, not that judgment call — so
# every non-None decision this module returns must still go through
# confirmation before anything runs. See
# docs/superpowers/specs/2026-08-14-model-tool-calling-design.md.

import json

from riya.ai.generation import GenerationConfig


ROUTER_SYSTEM_PROMPT = (
    "You control tools on this computer. Given the user's message, "
    "decide whether to call one of the available tools, or take no "
    "action. Respond with JSON only: "
    '{"tool": <tool name or null>, "arguments": {...}}. '
    "If nothing in the message calls for a tool, respond with "
    '{"tool": null, "arguments": {}}.'
)


class ToolRouter:
    """Decides whether a chat message should trigger a tool call.

    route_fn, when given, replaces the grammar-constrained backend call
    entirely: route_fn(message, tools) -> dict | None. This is what lets
    tests exercise routing without a real model, the same way
    MockModelBackend lets ChatService be tested without one.
    """

    def __init__(self, backend, route_fn=None):
        self.backend = backend
        self.route_fn = route_fn

    def route(self, message: str, tools: list) -> dict | None:
        if not tools:
            return None

        if self.route_fn is not None:
            try:
                decision = self.route_fn(message, tools)

            except Exception:
                return None

            return self._normalize(decision, tools)

        try:
            decision = self._route_with_grammar(message, tools)

        except Exception:
            return None

        return self._normalize(decision, tools)

    def _route_with_grammar(self, message: str, tools: list) -> dict | None:
        from llama_cpp import LlamaGrammar

        names = [tool.name for tool in tools]

        schema = {
            "type": "object",
            "properties": {
                "tool": {
                    "type": ["string", "null"],
                    "enum": [*names, None],
                },
                "arguments": {"type": "object"},
            },
            "required": ["tool"],
        }

        grammar = LlamaGrammar.from_json_schema(json.dumps(schema))

        system_content = ROUTER_SYSTEM_PROMPT + "\n\n" + self._describe_tools(tools)

        messages = [
            {"role": "system", "content": system_content},
            {"role": "user", "content": message},
        ]

        config = GenerationConfig(max_tokens=200, temperature=0.1)

        # LlamaCppBackend.chat()/MockModelBackend.chat() both take
        # (messages, config) with no grammar support — grammar objects
        # are backend-specific (llama_cpp only), so a real LlamaCppBackend
        # is called directly via its underlying model; any other backend
        # (MockModelBackend and the test doubles in this file) falls back
        # to its normal .chat(), which simply won't be grammar-constrained.
        response = self._chat_with_grammar(messages, config, grammar)

        return json.loads(response.text)

    @staticmethod
    def _describe_tools(tools: list) -> str:
        """Build a short per-tool reference so the model has argument
        key names to route against, instead of guessing them blind.
        """

        lines = ["Available tools:"]

        for tool in tools:
            line = f"- {tool.name}: {tool.description}"

            properties = tool.input_schema.get("properties", {})

            if properties:
                required = set(tool.input_schema.get("required", []))
                arg_descriptions = []

                for key, spec in properties.items():
                    arg_type = spec.get("type", "any") if isinstance(spec, dict) else "any"
                    marker = " (required)" if key in required else ""
                    arg_descriptions.append(f"{key}: {arg_type}{marker}")

                line += f" Arguments: {{{', '.join(arg_descriptions)}}}"

            lines.append(line)

        return "\n".join(lines)

    def _chat_with_grammar(self, messages, config, grammar):
        from riya.ai.backends.llama_cpp import LlamaCppBackend

        if isinstance(self.backend, LlamaCppBackend):
            if not self.backend.is_loaded():
                raise RuntimeError("No model loaded")

            raw = self.backend._model.create_chat_completion(
                messages=messages,
                max_tokens=config.max_tokens,
                temperature=config.temperature,
                grammar=grammar,
                stream=False,
            )

            return self._response_from_raw(raw)

        return self.backend.chat(messages, config)

    @staticmethod
    def _response_from_raw(raw):
        from riya.ai.response import ModelResponse

        return ModelResponse(text=raw["choices"][0]["message"]["content"])

    @staticmethod
    def _normalize(decision, tools) -> dict | None:
        if not isinstance(decision, dict):
            return None

        if "tool" not in decision:
            return None

        tool_name = decision["tool"]

        if tool_name is None:
            return None

        if not isinstance(tool_name, str):
            return None

        names = {tool.name for tool in tools}

        if tool_name not in names:
            return None

        arguments = decision.get("arguments", {})

        if not isinstance(arguments, dict):
            return None

        return {"tool": tool_name, "arguments": arguments}
