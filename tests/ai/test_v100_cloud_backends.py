import json

import pytest

from riya.ai.backend import ModelBackend
from riya.ai.backends.cloud import (
    AnthropicBackend,
    BackendError,
    GeminiBackend,
    OpenAICompatBackend,
    gemini_schema,
    safe_tool_name,
)
from riya.ai.generation import GenerationConfig
from riya.ai.model import Model
from riya.ai.providers import NoBackendError, resolve_backend
from riya.ai.toolturn import tool_spec
from riya.tools.definition import Tool

CONFIG = GenerationConfig()
SPEC = [{"name": "os.volume_set", "description": "Set volume", "parameters": {
    "type": "object", "properties": {"level": {"type": "integer"}}, "required": ["level"]}}]
MESSAGES = [
    {"role": "system", "content": "be brief"},
    {"role": "user", "content": "volume 30"},
]


class Resp:
    def __init__(self, status=200, payload=None, text=None):
        self.status_code = status
        self._payload = payload
        self.text = text if text is not None else json.dumps(payload)

    def json(self):
        return self._payload


class Session:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, headers=None, json=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "body": json})
        item = self.responses.pop(0)

        if isinstance(item, Exception):
            raise item

        return item

    def get(self, url, timeout=None):
        item = self.responses.pop(0)

        if isinstance(item, Exception):
            raise item

        return item


# -- Anthropic ------------------------------------------------------------


def test_anthropic_request_and_tool_use_parsing():
    session = Session(Resp(payload={
        "content": [{"type": "text", "text": "Setting it."},
                    {"type": "tool_use", "id": "tu_1", "name": "os_volume_set", "input": {"level": 30}}],
        "stop_reason": "tool_use", "usage": {"input_tokens": 10, "output_tokens": 5}}))
    backend = AnthropicBackend(api_key="sk-secret", session=session)

    turn = backend.chat_with_tools(MESSAGES, SPEC, CONFIG)

    call = session.calls[0]
    assert call["url"] == "https://api.anthropic.com/v1/messages"
    assert call["headers"]["x-api-key"] == "sk-secret"
    assert call["headers"]["anthropic-version"] == "2023-06-01"
    assert call["body"]["model"] == "claude-sonnet-5-5"
    assert call["body"]["system"] == "be brief"
    assert call["body"]["tools"][0]["name"] == "os_volume_set"
    assert call["body"]["tools"][0]["input_schema"]["required"] == ["level"]
    assert turn.text == "Setting it."
    assert turn.tool_calls[0].name == "os.volume_set"  # mapped back from the wire name
    assert turn.tool_calls[0].arguments == {"level": 30}
    assert (turn.prompt_tokens, turn.completion_tokens) == (10, 5)


def test_anthropic_default_and_fast_models():
    assert AnthropicBackend(api_key="k").model_name == "claude-sonnet-5-5"
    from riya.ai.backends.cloud import ANTHROPIC_FAST_MODEL

    assert ANTHROPIC_FAST_MODEL == "claude-haiku-5-5"


def test_anthropic_converts_tool_results_and_merges_roles():
    history = MESSAGES + [
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "t1", "name": "os.volume_set", "arguments": {"level": 30}},
            {"id": "t2", "name": "os.battery", "arguments": {}}]},
        {"role": "tool", "tool_call_id": "t1", "name": "os.volume_set", "content": "ok"},
        {"role": "tool", "tool_call_id": "t2", "name": "os.battery", "content": "90%"},
    ]

    system, converted = AnthropicBackend.convert_messages(history)

    assert system == "be brief"
    assert [m["role"] for m in converted] == ["user", "assistant", "user"]
    assert [b["type"] for b in converted[1]["content"]] == ["tool_use", "tool_use"]
    assert [b["tool_use_id"] for b in converted[2]["content"]] == ["t1", "t2"]


# -- OpenAI-compatible ------------------------------------------------------


def test_openai_compat_request_and_tool_calls():
    session = Session(Resp(payload={
        "choices": [{"message": {"content": None, "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "os_volume_set", "arguments": "{\"level\": 40}"}}]},
            "finish_reason": "tool_calls"}],
        "usage": {"prompt_tokens": 7, "completion_tokens": 3}}))
    backend = OpenAICompatBackend(api_key="k", model="m", base_url="http://localhost:11434/v1/", session=session)

    turn = backend.chat_with_tools(MESSAGES, SPEC, CONFIG)

    call = session.calls[0]
    assert call["url"] == "http://localhost:11434/v1/chat/completions"
    assert call["headers"]["authorization"] == "Bearer k"
    assert call["body"]["tools"][0]["function"]["name"] == "os_volume_set"
    assert turn.tool_calls[0].name == "os.volume_set"
    assert turn.tool_calls[0].arguments == {"level": 40}


def test_openai_compat_without_key_sends_no_auth_header():
    session = Session(Resp(payload={"choices": [{"message": {"content": "hi"}}]}))
    backend = OpenAICompatBackend(model="m", base_url="http://localhost:11434/v1", session=session)

    assert backend.chat(MESSAGES, CONFIG).text == "hi"
    assert "authorization" not in session.calls[0]["headers"]


def test_openai_tool_message_conversion_serialises_arguments():
    out = OpenAICompatBackend.convert_messages([
        {"role": "assistant", "content": "", "tool_calls": [{"id": "a", "name": "x.y", "arguments": {"n": 1}}]},
        {"role": "tool", "tool_call_id": "a", "name": "x.y", "content": "done"},
    ])

    assert out[0]["tool_calls"][0]["function"] == {"name": "x_y", "arguments": "{\"n\": 1}"}
    assert out[1] == {"role": "tool", "tool_call_id": "a", "content": "done"}


def test_openai_bad_arguments_json_becomes_empty_dict():
    backend = OpenAICompatBackend(model="m")
    turn = backend._parse({"choices": [{"message": {"tool_calls": [
        {"id": "1", "function": {"name": "t", "arguments": "{not json"}}]}}]})

    assert turn.tool_calls[0].arguments == {}


# -- Gemini -----------------------------------------------------------------


def test_gemini_request_response_and_header_key():
    parts = [{"functionCall": {"name": "os_volume_set", "args": {"level": 20}}, "thoughtSignature": "sig"}]
    session = Session(Resp(payload={"candidates": [{"content": {"parts": parts}, "finishReason": "STOP"}],
                                    "usageMetadata": {"promptTokenCount": 4, "candidatesTokenCount": 2}}))
    backend = GeminiBackend(api_key="g-key", session=session)

    turn = backend.chat_with_tools(MESSAGES, SPEC, CONFIG)

    call = session.calls[0]
    assert call["url"].endswith("/v1beta/models/gemini-2.5-flash:generateContent")
    assert "g-key" not in call["url"]
    assert call["headers"]["x-goog-api-key"] == "g-key"
    assert call["body"]["systemInstruction"]["parts"][0]["text"] == "be brief"
    assert call["body"]["tools"][0]["functionDeclarations"][0]["name"] == "os_volume_set"
    assert turn.tool_calls[0].arguments == {"level": 20}
    # Thought signatures must be echoed back on the next turn.
    _, contents = GeminiBackend.convert_messages(MESSAGES + [turn.to_message()])
    assert contents[-1]["role"] == "model" and contents[-1]["parts"] == parts


def test_gemini_schema_strips_unsupported_keys():
    cleaned = gemini_schema({"type": "object", "additionalProperties": False,
                             "properties": {"a": {"type": "string", "default": "x", "title": "A"}}})

    assert cleaned == {"type": "object", "properties": {"a": {"type": "string"}}}


def test_gemini_blocked_prompt_is_a_clear_error():
    backend = GeminiBackend(api_key="k", session=Session(Resp(payload={"promptFeedback": {"blockReason": "SAFETY"}})))

    with pytest.raises(BackendError, match="SAFETY"):
        backend.chat(MESSAGES, CONFIG)


# -- shared behaviour ---------------------------------------------------------


def test_cloud_backends_satisfy_the_backend_interface():
    for backend in (AnthropicBackend(api_key="k"), OpenAICompatBackend(model="m"), GeminiBackend(api_key="k")):
        assert isinstance(backend, ModelBackend)
        assert backend.supports_tools

    backend = OpenAICompatBackend()
    assert not backend.is_loaded()
    backend.load(Model(name="gpt-x", path="", backend="openai"))
    assert backend.is_loaded() and backend.model_name == "gpt-x"


def test_generate_and_stream_use_chat():
    session = Session(Resp(payload={"choices": [{"message": {"content": "hello"}}]}),
                      Resp(payload={"choices": [{"message": {"content": "again"}}]}))
    backend = OpenAICompatBackend(model="m", session=session)

    assert backend.generate("hi", CONFIG).text == "hello"
    assert list(backend.stream("hi", CONFIG)) == ["again"]


def test_retries_on_rate_limit_then_succeeds():
    sleeps = []
    session = Session(Resp(429, text="slow down"), Resp(payload={"choices": [{"message": {"content": "ok"}}]}))
    backend = OpenAICompatBackend(model="m", session=session, sleep=sleeps.append)

    assert backend.chat(MESSAGES, CONFIG).text == "ok"
    assert len(session.calls) == 2 and sleeps == [1]


def test_error_never_leaks_the_api_key():
    session = Session(Resp(401, text="bad key sk-secret-123"))
    backend = OpenAICompatBackend(api_key="sk-secret-123", model="m", session=session)

    with pytest.raises(BackendError) as error:
        backend.chat(MESSAGES, CONFIG)

    assert "sk-secret-123" not in str(error.value)
    assert "401" in str(error.value)
    assert len(session.calls) == 1  # 401 is not retried


def test_network_exception_is_wrapped_and_scrubbed():
    session = Session(ConnectionError("cannot reach sk-abc"), ConnectionError("cannot reach sk-abc"),
                      ConnectionError("cannot reach sk-abc"))
    backend = OpenAICompatBackend(api_key="sk-abc", model="m", session=session, sleep=lambda s: None)

    with pytest.raises(BackendError) as error:
        backend.chat(MESSAGES, CONFIG)

    assert "sk-abc" not in str(error.value)


def test_no_model_selected_is_an_error():
    with pytest.raises(BackendError, match="no model"):
        OpenAICompatBackend().chat(MESSAGES, CONFIG)


def test_safe_tool_name():
    assert safe_tool_name("mcp.my server.do:it") == "mcp_my_server_do_it"
    assert len(safe_tool_name("a" * 100)) == 64


def test_tool_spec_reads_schema_or_handler_signature():
    def handler(target: str, count: int = 1):
        return target

    spec = tool_spec(Tool(name="demo.x", description="Demo", handler=handler))

    assert spec["parameters"]["properties"] == {"target": {"type": "string"}, "count": {"type": "integer"}}
    assert spec["parameters"]["required"] == ["target"]


# -- auto-pick (local first; cloud only when switched on) -------------------


def pick(env=None, ollama=None, **kwargs):
    return resolve_backend(env=env or {}, config={}, probe=lambda session=None: ollama,
                           local_factory=lambda: ("LOCAL", "gguf"), brain_factory=lambda m: f"brain:{m}", **kwargs)


def test_cloud_key_is_ignored_unless_cloud_is_switched_on():
    choice = pick({"ANTHROPIC_API_KEY": "k"}, ollama=["llama3"])

    assert choice.provider == "ollama"


def test_autopick_uses_cloud_key_when_switched_on():
    choice = pick({"ANTHROPIC_API_KEY": "k", "RIYA_CLOUD": "1"}, ollama=["llama3"])

    assert choice.provider == "anthropic" and choice.model == "claude-sonnet-5-5"
    assert pick({"ANTHROPIC_API_KEY": "k"}, ollama=["llama3"], cloud=True).provider == "anthropic"


def test_offline_mode_overrides_cloud_switch():
    choice = pick({"ANTHROPIC_API_KEY": "k", "RIYA_CLOUD": "1", "RIYA_OFFLINE": "1"}, ollama=["llama3"], cloud=True)

    assert choice.provider == "ollama"


def test_autopick_fast_tier_uses_haiku():
    assert pick({"ANTHROPIC_API_KEY": "k"}, cloud=True, fast=True).model == "claude-haiku-5-5"


@pytest.mark.parametrize("var,provider", [
    ("OPENAI_API_KEY", "openai"), ("GROQ_API_KEY", "groq"),
    ("OPENROUTER_API_KEY", "openrouter"), ("GEMINI_API_KEY", "gemini"), ("GOOGLE_API_KEY", "gemini"),
])
def test_autopick_each_cloud_provider(var, provider):
    assert pick({var: "k"}, cloud=True).provider == provider


def test_autopick_runs_local_ollama_then_gguf():
    ollama = pick(ollama=["nomic-embed-text:latest", "moondream:latest", "qwen3.5:4b"])

    assert ollama.provider == "ollama" and ollama.model == "qwen3.5:4b"
    assert ollama.backend == "brain:qwen3.5:4b"

    local = pick(ollama=None)

    assert local.provider == "local" and local.backend == "LOCAL"


def test_autopick_prefers_known_model_families_over_unknown_tags():
    assert pick(ollama=["custom-thing:latest", "llama3.2:3b", "gemma3:4b"]).model == "llama3.2:3b"
    assert pick(ollama=["acme-tuned:1b", "qwen3.5:2b-q4_K_M"]).model == "qwen3.5:2b-q4_K_M"


def test_autopick_never_requires_any_particular_custom_model():
    assert pick(ollama=["some-custom-tag:latest"]).model == "some-custom-tag:latest"
    assert pick(ollama=["nomic-embed-text:latest"]).provider == "local"


def test_local_planner_makes_a_two_tier_brain():
    class Brain:
        def __init__(self, name):
            self.model_name = name

    choice = resolve_backend(env={"RIYA_PLANNER_MODEL": "big:8b"}, config={}, probe=lambda s=None: ["small:2b", "big:8b"],
                             brain_factory=Brain, local_factory=lambda: ("L", "g"))

    assert choice.backend.__class__.__name__ == "TieredBrain" and "planner" in choice.model


def test_explicit_cloud_provider_needs_cloud_switched_on():
    with pytest.raises(NoBackendError, match="ai.cloud on"):
        pick({"RIYA_AI_PROVIDER": "groq", "GROQ_API_KEY": "k"})

    choice = pick({"RIYA_AI_PROVIDER": "groq", "GROQ_API_KEY": "k", "RIYA_AI_MODEL": "m1",
                   "ANTHROPIC_API_KEY": "other"}, cloud=True)

    assert (choice.provider, choice.model) == ("groq", "m1")


def test_explicit_cloud_provider_is_blocked_offline():
    with pytest.raises(NoBackendError, match="offline"):
        pick({"RIYA_AI_PROVIDER": "groq", "GROQ_API_KEY": "k", "RIYA_OFFLINE": "1"}, cloud=True)


def test_explicit_provider_without_key_explains_how_to_fix():
    with pytest.raises(NoBackendError, match="ANTHROPIC_API_KEY"):
        pick({"RIYA_AI_PROVIDER": "anthropic"}, cloud=True)


def test_custom_openai_compatible_needs_base_url():
    with pytest.raises(NoBackendError, match="BASE_URL"):
        pick({"RIYA_AI_PROVIDER": "custom"})

    choice = pick({"RIYA_AI_PROVIDER": "custom", "RIYA_AI_BASE_URL": "http://h/v1", "RIYA_AI_MODEL": "m"})

    assert choice.backend.base_url == "http://h/v1"


def test_key_found_in_secret_store(monkeypatch):
    from riya.connect import secrets

    monkeypatch.setattr(secrets, "_keyring", lambda: None)
    secrets.set_secret("ai.groq", "stored-key")

    assert pick({}, cloud=True).provider == "groq"


def test_no_local_model_message_points_to_setup():
    from riya.ai.providers import _default_local

    try:
        _default_local()
    except NoBackendError as error:
        assert "riya setup local" in str(error)
