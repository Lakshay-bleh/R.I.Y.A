from riya.ai.conversation import Conversation, Message


def test_empty_conversation():
    conversation = Conversation()

    assert len(conversation) == 0
    assert conversation.to_prompt() == ""


def test_add_user_message():
    conversation = Conversation()

    message = conversation.add_user("Hello")

    assert isinstance(message, Message)
    assert message.role == "user"
    assert message.content == "Hello"
    assert len(conversation) == 1


def test_add_assistant_message():
    conversation = Conversation()

    message = conversation.add_assistant("Hi!")

    assert message.role == "assistant"
    assert message.content == "Hi!"


def test_add_system_message():
    conversation = Conversation()

    message = conversation.add_system("You are RIYA.")

    assert message.role == "system"
    assert message.content == "You are RIYA."


def test_conversation_order():
    conversation = Conversation()

    conversation.add_user("Hello")
    conversation.add_assistant("Hi")
    conversation.add_user("How are you?")

    assert [m.role for m in conversation.messages] == [
        "user",
        "assistant",
        "user",
    ]


def test_to_prompt():
    conversation = Conversation()

    conversation.add_user("My name is Lakshay")
    conversation.add_assistant("Nice to meet you!")
    conversation.add_user("What's my name?")

    assert conversation.to_prompt() == (
        "User: My name is Lakshay\n"
        "Assistant: Nice to meet you!\n"
        "User: What's my name?"
    )


def test_to_prompt_with_system_message():
    conversation = Conversation()

    conversation.add_system("You are RIYA.")
    conversation.add_user("Hello")

    assert conversation.to_prompt() == (
        "System: You are RIYA.\n"
        "User: Hello"
    )


def test_clear():
    conversation = Conversation()

    conversation.add_user("Hello")
    conversation.add_assistant("Hi")

    conversation.clear()

    assert len(conversation) == 0
    assert conversation.to_prompt() == ""

def test_to_messages_empty():
    conversation = Conversation()

    assert conversation.to_messages() == []


def test_to_messages_roles_and_content():
    conversation = Conversation()

    conversation.add_system("You are RIYA.")
    conversation.add_user("Hello")
    conversation.add_assistant("Hi there")

    assert conversation.to_messages() == [
        {"role": "system", "content": "You are RIYA."},
        {"role": "user", "content": "Hello"},
        {"role": "assistant", "content": "Hi there"},
    ]


def test_to_messages_reflects_clear():
    conversation = Conversation()

    conversation.add_user("Secret context")
    conversation.clear()

    assert conversation.to_messages() == []
