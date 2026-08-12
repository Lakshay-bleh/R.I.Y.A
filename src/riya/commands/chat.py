from riya.ai.api import get_chat_service


class ChatCommand:
    name = "chat"
    description = "Start an interactive AI conversation."

    def __init__(self, chat=None):
        self.chat = chat

    def run(self) -> None:
        if self.chat is None:
            self.chat = get_chat_service()

        print("RIYA Chat")
        print("Type /exit to leave, /clear to reset.")
        print()

        while True:
            try:
                message = input("You: ")
            except (EOFError, KeyboardInterrupt):
                print()
                return

            message = message.strip()

            if not message:
                continue

            if message == "/exit":
                return

            if message == "/clear":
                self.chat.clear()
                print("Conversation cleared.")
                print()
                continue

            print("RIYA: ", end="", flush=True)

            try:
                for chunk in self.chat.stream(message):
                    print(chunk, end="", flush=True)

                print()
                print()

            except KeyboardInterrupt:
                print()
                print("Generation interrupted.")
                print()

            except Exception as exc:
                print()
                print(f"Error: {exc}")
                print()


def chat_command(args):
    ChatCommand().run()