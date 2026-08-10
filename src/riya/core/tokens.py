from dataclasses import dataclass
from enum import Enum, auto


class TokenType(Enum):
    # ---------- Literals ----------
    WORD = auto()

    # ---------- Operators ----------
    PIPE = auto()              # |
    SEMICOLON = auto()         # ;

    AND = auto()               # &&
    OR = auto()                # ||

    BACKGROUND = auto()        # &

    # ---------- Redirection ----------
    REDIRECT_OUT = auto()      # >
    APPEND = auto()            # >>
    REDIRECT_IN = auto()       # <

    # ---------- Grouping ----------
    LPAREN = auto()            # (
    RPAREN = auto()            # )

    # ---------- End ----------
    EOF = auto()


@dataclass(slots=True, frozen=True)
class Token:
    """
    A single token produced by the lexer.
    """

    type: TokenType
    value: str

    def __repr__(self):
        return f"{self.type.name}({self.value!r})"