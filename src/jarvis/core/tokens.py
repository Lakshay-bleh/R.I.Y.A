from dataclasses import dataclass
from enum import Enum, auto


class TokenType(Enum):
    # Basic
    WORD = auto()

    # Operators
    PIPE = auto()              # |
    SEMICOLON = auto()         # ;

    AND = auto()               # &&
    OR = auto()                # ||

    # Redirection
    REDIRECT_OUT = auto()      # >
    APPEND = auto()            # >>
    REDIRECT_IN = auto()       # <

    # Grouping
    LPAREN = auto()            # (
    RPAREN = auto()            # )

    # Special
    EOF = auto()


@dataclass(slots=True)
class Token:
    type: TokenType
    value: str

    def __repr__(self):
        return f"{self.type.name}({self.value!r})"