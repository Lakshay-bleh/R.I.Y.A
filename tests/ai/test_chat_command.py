from riya.ai.chat import ChatService
from riya.ai.conversation import Conversation
from riya.commands.chat import ChatCommand


class FakeChatService:
    def __init__(self):
        self.conversation = Conversation()
        self.messages = []

    def stream(self, message, config=None):
        self.messages.append(message)

        yield "Hello "
        yield "from "
        yield "RIYA!"

    def clear(self):
        self.conversation.clear()


def test_chat_command_exists():
    chat = FakeChatService()

    command = ChatCommand(chat)

    assert command.name == "chat"
    assert command.description


def test_chat_stream():
    chat = FakeChatService()

    result = "".join(
        chat.stream("Hello")
    )

    assert result == "Hello from RIYA!"


def test_chat_command_stream():
    chat = FakeChatService()

    command = ChatCommand(chat)

    assert command.chat is chat