import sys

from riya import __version__
from riya.core.initializer import initialize
from riya.core.prompt import build_prompt
from riya.core.parser import parse
from riya.core.executor import execute
from riya.core.terminal import read


def selftest():
    """Headless check that the app is wired up. Used by CI on the binary.

    A PyInstaller build silently dropped the whole plugin package once
    (riya.plugins.examples had no __init__.py, so it was a namespace
    package and never got bundled). --version still passed, so nothing
    caught it. This exercises the parts that were missing.
    """

    initialize()

    from riya.core.registry import commands

    required = ["help", "exit", "plugin-list", "plugin-new", "jarvis", "ask"]
    missing = [name for name in required if name not in commands]

    if missing:
        print(f"SELFTEST FAILED - missing commands: {', '.join(missing)}")
        return 1

    print(
        f"SELFTEST OK - RIYA {__version__}, "
        f"{len(commands)} commands, plugin system loaded"
    )
    return 0


def main():
    # Support: riya --version
    if len(sys.argv) > 1 and sys.argv[1] in ("--version", "-V"):
        print(f"RIYA {__version__}")
        return 0

    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        return selftest()

    # riya jarvis ... / riya ask ... run the assistant directly, so it can be
    # started from a service or a shortcut without the shell prompt.
    if len(sys.argv) > 1 and sys.argv[1] in ("jarvis", "ask"):
        from riya.commands.jarvis import ask_command, jarvis_command

        handler = jarvis_command if sys.argv[1] == "jarvis" else ask_command

        return handler(sys.argv[2:])

    initialize()

    while True:

        try:
            raw_input = read(build_prompt()).strip()

        except (EOFError, KeyboardInterrupt):
            print()
            return 0

        if not raw_input:
            continue

        program = parse(raw_input)

        if program is None:
            continue

        try:
            execute(program)

        except SystemExit:
            raise

        except Exception as e:
            print(f"Error: {e}")


if __name__ == "__main__":
    sys.exit(main())