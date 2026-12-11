from riya.cli_ext import cmd_speak


def speak(args):
    """Say the text out loud (offline text-to-speech)."""

    cmd_speak(list(args or []))
