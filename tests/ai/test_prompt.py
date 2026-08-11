import pytest

from riya.ai.prompt import Prompt, PromptBuilder


def test_prompt_creation():
    prompt = Prompt("Hello")

    assert prompt.text == "Hello"
    assert str(prompt) == "Hello"


def test_prompt_rejects_empty_text():
    with pytest.raises(ValueError):
        Prompt("")


def test_prompt_rejects_whitespace():
    with pytest.raises(ValueError):
        Prompt("   ")


def test_prompt_builder_user():
    prompt = PromptBuilder().user("Hello").build()

    assert prompt.text == (
        "User: Hello\n"
        "Assistant:"
    )


def test_prompt_builder_system_and_user():
    prompt = (
        PromptBuilder()
        .system("You are RIYA.")
        .user("Hello")
        .build()
    )

    assert prompt.text == (
        "System: You are RIYA.\n"
        "User: Hello\n"
        "Assistant:"
    )


def test_prompt_builder_requires_user():
    with pytest.raises(ValueError):
        PromptBuilder().build()


def test_prompt_builder_rejects_empty_system():
    with pytest.raises(ValueError):
        PromptBuilder().system("")


def test_prompt_builder_rejects_empty_user():
    with pytest.raises(ValueError):
        PromptBuilder().user("")