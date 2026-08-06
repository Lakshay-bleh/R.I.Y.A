from jarvis.core.initializer import initialize
from jarvis.core.history_store import add_history
from jarvis.core.prompt import build_prompt
from jarvis.core.parser import parse
from jarvis.core.executor import execute
from jarvis.core.terminal import read

def main():
    initialize()

    while True:
        raw_input = read(build_prompt()).strip()

        if not raw_input:
            continue

        add_history(raw_input)

        parsed = parse(raw_input)

        if parsed is None:
            continue

        try:
            execute(parsed)
        except Exception as e:
            print(f"Error: {e}")