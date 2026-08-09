import sys

from jarvis.cli import main

if __name__ == "__main__":
    # Propagate the return code. Without sys.exit() the process always exited
    # 0, so a failing --selftest could not fail a CI build.
    sys.exit(main())
