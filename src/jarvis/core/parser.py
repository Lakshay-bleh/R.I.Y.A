# Parses the data and Understand what the user typed.
import shlex
from dataclasses import dataclass


@dataclass
class ParsedCommand:
    command: str
    args: list[str]
    tokens: list[str]


def parse(raw_input: str) -> ParsedCommand | None:
    """
    Parse raw user input into a structured command.
    """

    try:
        tokens = shlex.split(raw_input)
    except ValueError as e:
        print(f"Parse error: {e}")
        return None

    if not tokens:
        return None

    return ParsedCommand(
        command=tokens[0].lower(),
        args=tokens[1:],
        tokens=tokens,
    )