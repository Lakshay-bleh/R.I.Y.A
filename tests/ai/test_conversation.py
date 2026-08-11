from riya.ai.conversation import Conversation, Message


def test_conversation_starts_empty():
    conversation = Conversation()

    assert len(conversation) == 0
    assert conversation.messages == []


def test_add_message():
    conversation = Conversation()

    message = conversation.add(
        "user",
        "Hello",
    )

    assert isinstance(message, Message)
    assert message.role == "user"
    assert message.content == "Hello"
    assert len(conversation) == 1


def test_add_user():
    conversation = Conversation()

    conversation.add_user("Hello")

    assert conversation.messages[0].role == "user"
    assert conversation.messages[0].content == "Hello"


def test_add_assistant():
    conversation = Conversation()

    conversation.add_assistant("Hi!")

    assert conversation.messages[0].role == "assistant"
    assert conversation.messages[0].content == "Hi!"


def test_add_system():
    conversation = Conversation()

    conversation.add_system("You are RIYA.")

    assert conversation.messages[0].role == "system"
    assert conversation.messages[0].content == "You are RIYA."


def test_conversation_preserves_order():
    conversation = Conversation()

    conversation.add_user("Hello")
    conversation.add_assistant("Hi!")
    conversation.add_user("How are you?")

    assert [message.role for message in conversation.messages] == [
        "user",
        "assistant",
        "user",
    ]


def test_clear():
    conversation = Conversation()

    conversation.add_user("Hello")
    conversation.add_assistant("Hi!")

    conversation.clear()

    assert len(conversation) == 0
    assert conversation.messages == []

def test_to_prompt():
    conversation = Conversation()

    conversation.add_user("My name is Lakshay")
    conversation.add_assistant("Nice to meet you!")
    conversation.add_user("What's my name?")

    prompt = conversation.to_prompt()

    assert prompt == (
        "User: My name is Lakshay\n"
        "Assistant: Nice to meet you!\n"
        "User: What's my name?"
    )


def test_to_prompt_with_system_message():
    conversation = Conversation()

    conversation.add_system("You are RIYA.")
    conversation.add_user("Hello")

    prompt = conversation.to_prompt()

    assert prompt == (
        "System: You are RIYA.\n"
        "User: Hello"
    )


def test_empty_conversation_prompt():
    conversation = Conversation()

    assert conversation.to_prompt() == ""