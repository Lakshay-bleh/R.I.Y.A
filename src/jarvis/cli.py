import sys

from jarvis import __version__
from jarvis.core.initializer import initialize
from jarvis.core.prompt import build_prompt
from jarvis.core.parser import parse
from jarvis.core.executor import execute
from jarvis.core.terminal import read


def main():
    # Handled before the interactive session starts so the binary can be
    # smoke-tested on a machine with no TTY (this is what CI runs).
    if len(sys.argv) > 1 and sys.argv[1] in ("--version", "-V"):
        print(f"JARVIS {__version__}")
        return 0

    initialize()

    while True:
        try:
            raw_input = read(build_prompt()).strip()
        except (EOFError, KeyboardInterrupt):
            # Ctrl-D / Ctrl-C should quit cleanly instead of dumping a traceback.
            print()
            return 0

        if not raw_input:
            continue

        parsed = parse(raw_input)

        if parsed is None:
            continue

        try:
            execute(parsed)
        except SystemExit:
            raise
        except Exception as e:
            print(f"Error: {e}")


if __name__ == "__main__":
    sys.exit(main())
