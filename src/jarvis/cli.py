import sys

from jarvis import __version__
from jarvis.core.initializer import initialize
from jarvis.core.prompt import build_prompt
from jarvis.core.parser import parse
from jarvis.core.executor import execute
from jarvis.core.terminal import read


def main():
    # Support: jarvis --version
    if len(sys.argv) > 1 and sys.argv[1] in ("--version", "-V"):
        print(f"JARVIS {__version__}")
        return 0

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