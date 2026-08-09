import sys

from jarvis import __version__
from jarvis.core.initializer import initialize
from jarvis.core.prompt import build_prompt
from jarvis.core.parser import parse
from jarvis.core.executor import execute
from jarvis.core.terminal import read


def selftest():
    """Headless check that the app is wired up. Used by CI on the binary.

    A PyInstaller build silently dropped the whole plugin package once
    (jarvis.plugins.examples had no __init__.py, so it was a namespace
    package and never got bundled). --version still passed, so nothing
    caught it. This exercises the parts that were missing.
    """

    initialize()

    from jarvis.core.registry import commands

    required = ["help", "exit", "plugin-list", "plugin-new"]
    missing = [name for name in required if name not in commands]

    if missing:
        print(f"SELFTEST FAILED - missing commands: {', '.join(missing)}")
        return 1

    print(
        f"SELFTEST OK - JARVIS {__version__}, "
        f"{len(commands)} commands, plugin system loaded"
    )
    return 0


def main():
    # Support: jarvis --version
    if len(sys.argv) > 1 and sys.argv[1] in ("--version", "-V"):
        print(f"JARVIS {__version__}")
        return 0

    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        return selftest()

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