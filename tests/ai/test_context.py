from riya.ai.context import ContextManager


def test_context_add_and_prune():
    cm = ContextManager(max_tokens=2)
    cm.add_message("c1", "hello")
    cm.add_message("c1", "world")
    ctx = cm.get_context("c1")
    assert isinstance(ctx, list)
    # add a long message to trigger prune
    cm.add_message("c1", "x" * 1000)
    assert len(cm.get_context("c1")) <= 3
from riya.ai.conversation import Conversation


def test_context_contains_previous_user_message():
    conversation = Conversation()

    conversation.add_user("My name is Lakshay")

    prompt = conversation.to_prompt()

    assert "My name is Lakshay" in prompt


def test_context_contains_previous_assistant_message():
    conversation = Conversation()

    conversation.add_user("Hello")
    conversation.add_assistant("Hi there")

    prompt = conversation.to_prompt()

    assert "Hello" in prompt
    assert "Hi there" in prompt


def test_context_preserves_order():
    conversation = Conversation()

    conversation.add_user("A")
    conversation.add_assistant("B")
    conversation.add_user("C")

    prompt = conversation.to_prompt()

    assert prompt.index("A") < prompt.index("B")
    assert prompt.index("B") < prompt.index("C")


def test_context_can_be_cleared():
    conversation = Conversation()

    conversation.add_user("Secret context")

    conversation.clear()

    assert "Secret context" not in conversation.to_prompt()