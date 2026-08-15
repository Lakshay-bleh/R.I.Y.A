"""Integration test for model-driven tool routing.

Every other routing test in tests/ai/test_chat.py uses a hand-built
registry/tool-double. This file is the one place that exercises the
ACTUAL default-registered tool set (riya.ai.api.get_tool_service())
flowing through ACTUAL ChatService routing with a REAL SafetyPolicy —
the gap the final whole-branch review flagged as having let three
Critical defects (leaked one-shot approvals, app.close's undisclosed
blast radius, and a TypeError escaping ChatService for schema-less
tools) ship unnoticed.
"""

import pytest

from riya.ai import api as ai_api
from riya.ai.chat import ChatService
from riya.ai.model import Model
from riya.ai.manager import ModelManager
from riya.ai.registry import ModelRegistry
from riya.ai.router import ToolRouter
from riya.ai.testing import MockModelBackend


@pytest.fixture(autouse=True)
def _reset_ai_state():
    ai_api.reset_state()
    yield
    ai_api.reset_state()


def make_chat_service(route_decision):
    """A ChatService wired with the real default tool set, a real
    SafetyPolicy, a mock model backend, and a recording confirm."""

    tools = ai_api.get_tool_service()

    model_registry = ModelRegistry()
    model_registry.register(
        Model(name="qwen", path="models/qwen.gguf", backend="mock", context_length=2048)
    )
    manager = ModelManager(model_registry, MockModelBackend())
    manager.load("qwen")

    router = ToolRouter(manager.backend, route_fn=lambda message, tools: route_decision)

    confirm_calls = []

    def confirm(tool, arguments, preview=None):
        confirm_calls.append((tool.name, arguments, preview))
        return confirm.result

    confirm.result = True

    chat = ChatService(manager, tools=tools, router=router, confirm=confirm)
    chat._confirm_calls = confirm_calls
    chat._confirm_fn = confirm

    return chat


def test_app_close_declined_does_not_execute():
    chat = make_chat_service({"tool": "app.close", "arguments": {"name": "definitely-not-a-real-process-xyz"}})
    chat._confirm_fn.result = False

    reply = chat.send("close definitely-not-a-real-process-xyz")

    assert reply
    assert len(chat._confirm_calls) == 1
    assert chat._confirm_calls[0][0] == "app.close"
    # Declining must not have executed the tool.
    assert "matched" not in reply.lower()


def test_app_close_approved_preview_mentions_process_count():
    chat = make_chat_service({"tool": "app.close", "arguments": {"name": "definitely-not-a-real-process-xyz"}})

    reply = chat.send("close definitely-not-a-real-process-xyz")

    assert reply
    assert len(chat._confirm_calls) == 1
    tool_name, arguments, preview = chat._confirm_calls[0]

    assert tool_name == "app.close"
    assert preview is not None
    assert "process(es)" in preview


def test_app_launch_with_name_argument_does_not_raise():
    # This is the exact scenario that used to crash: app.launch has no
    # input_schema, so the router argument key "name" collides with
    # execute_tool's own first positional parameter.
    chat = make_chat_service({"tool": "app.launch", "arguments": {"name": "firefox"}})

    reply = chat.send("launch firefox")

    # Must not raise. It either falls through to a normal reply (None
    # from the defensive TypeError catch) or, if it somehow executes
    # cleanly, returns a tool-shaped reply. Either is acceptable; a
    # raised exception is not.
    assert reply


def test_failed_execution_does_not_leave_a_leaked_approval():
    # A disabled tool fails before ever reaching SafetyPolicy.check(),
    # so the one-shot approval ChatService grants up front would
    # otherwise never be consumed by ApprovalStore.consume() and would
    # silently authorize a LATER turn with no confirmation at all.
    tools = ai_api.get_tool_service()
    tool = tools.get_tool("app.close")
    tool.disable()

    chat = make_chat_service({"tool": "app.close", "arguments": {"name": "definitely-not-a-real-process-xyz"}})

    reply = chat.send("close definitely-not-a-real-process-xyz")

    assert reply
    safety = tools.api.safety
    assert safety.approvals.is_approved("app.close") is False


def test_failed_preview_does_not_leave_a_leaked_approval_after_decline():
    # Same failure mode as test_failed_execution_does_not_leave_a_leaked_approval
    # above, but targeting the dry-run PREVIEW call specifically: the
    # tool is disabled, so the preview dispatch fails before ever
    # reaching SafetyPolicy.check(), leaving its one-shot approval
    # grant unconsumed. If the user then declines the confirmation
    # prompt, the real execution's dispatch (and its own revoke-on-
    # failure guard) never runs — so unless the preview's own grant is
    # separately revoked on failure, it leaks into a later turn and
    # would let app.close run for real with zero confirmation.
    tools = ai_api.get_tool_service()
    tool = tools.get_tool("app.close")
    tool.disable()

    chat = make_chat_service({"tool": "app.close", "arguments": {"name": "definitely-not-a-real-process-xyz"}})
    chat._confirm_fn.result = False

    reply = chat.send("close definitely-not-a-real-process-xyz")

    assert reply
    safety = tools.api.safety
    assert safety.approvals.is_approved("app.close") is False
