from riya.ai.api import get_chat_service


class ChatCommand:
    name = "chat"
    description = "Start an interactive AI conversation."

    def __init__(self, chat=None):
        self.chat = chat

    def _confirm(self, tool, arguments, preview=None) -> bool:
        formatted_arguments = ", ".join(
            f"{key}={value!r}" for key, value in arguments.items()
        )

        preview_text = f"[{preview}] " if preview else ""

        print()
        answer = input(
            f"Allow {tool.name}({formatted_arguments})? {preview_text}[y/N] "
        )

        return answer.strip().lower() in ("y", "yes")

    def _do(self, goal: str) -> None:
        """Hand a goal to the autonomous agent from inside the chat."""

        from riya.cli_ext import cmd_do

        print()
        cmd_do([goal])
        print()

    def run(self) -> None:
        if self.chat is None:
            self.chat = get_chat_service()

        # self.chat may be the process-wide memoized singleton from
        # get_chat_service() — mutating its .confirm permanently would
        # leak an input()-blocking callback to any other code in this
        # process that later calls get_chat_service() and gets the same
        # instance back. Scope the mutation to this run() call only.
        previous_confirm = self.chat.confirm
        self.chat.confirm = self._confirm

        try:
            print("RIYA Chat")
            print("Type /exit to leave, /clear to reset, /do <goal> to let RIYA act on your computer.")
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

                if message.startswith("/do "):
                    self._do(message[4:].strip())
                    continue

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
        finally:
            self.chat.confirm = previous_confirm


def chat_command(args):
    ChatCommand().run()
