from jarvis.core.ast import CommandNode, ProgramNode
from jarvis.core.lexer import Lexer
from jarvis.core.tokens import TokenType


class Parser:
    """
    Converts tokens into an Abstract Syntax Tree (AST).
    Parser v1 supports a single command only.
    """

    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0

    # --------------------------------------------------
    # Helpers
    # --------------------------------------------------

    def current(self):
        return self.tokens[self.position]

    def advance(self):
        if self.position < len(self.tokens) - 1:
            self.position += 1

    def expect(self, token_type):

        token = self.current()

        if token.type != token_type:
            raise SyntaxError(
                f"Expected {token_type.name}, got {token.type.name}"
            )

        self.advance()

        return token

    # --------------------------------------------------
    # Parser
    # --------------------------------------------------

    def parse_command(self):

        command = self.expect(TokenType.WORD).value.lower()

        args = []

        while self.current().type == TokenType.WORD:
            args.append(self.current().value)
            self.advance()

        return CommandNode(
            command=command,
            args=args,
        )

    def parse(self):

        node = self.parse_command()

        if self.current().type != TokenType.EOF:
            raise SyntaxError(
                f"Unexpected token '{self.current().value}'"
            )

        return ProgramNode(
            body=[node]
        )


# --------------------------------------------------
# Public API
# --------------------------------------------------

def parse(raw_input: str):

    try:
        lexer = Lexer(raw_input)
        tokens = lexer.tokenize()

        parser = Parser(tokens)

        return parser.parse()

    except SyntaxError as e:
        print(f"Parse error: {e}")
        return None