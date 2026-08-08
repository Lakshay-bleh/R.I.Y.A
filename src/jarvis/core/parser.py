from jarvis.core.ast import (
    CommandNode,
    ProgramNode,
    SequenceNode,
    RedirectNode,
    RedirectType,
    AndNode,
    OrNode,
    PipeNode,
    GroupNode,
    BackgroundNode
)

from jarvis.core.lexer import Lexer
from jarvis.core.tokens import TokenType


class Parser:
    """
    Converts tokens into an Abstract Syntax Tree (AST).

    Supported:
        help
        ls -la
        echo hi > out.txt
        echo hi >> out.txt
        cat < file.txt
    """

    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0

    # ==================================================
    # Helpers
    # ==================================================

    def current(self):
        return self.tokens[self.position]

    def advance(self):
        if self.position < len(self.tokens) - 1:
            self.position += 1

    def match(self, token_type):
        return self.current().type == token_type

    def expect(self, token_type):

        token = self.current()

        if token.type != token_type:
            raise SyntaxError(
                f"Expected {token_type.name}, got {token.type.name}"
            )

        self.advance()

        return token


    # ==================================================
    # Program
    # ==================================================

    def parse(self):

        node = self.parse_sequence()

        self.expect(TokenType.EOF)

        return ProgramNode(
            body=[node]
        )
    
    # =================================================
    # Sequence
    # =================================================
    def parse_sequence(self):

        commands = [
            self.parse_logical()
        ]

        while self.match(TokenType.SEMICOLON):

            self.advance()

            commands.append(
                self.parse_logical()
            )

        if len(commands) == 1:
            return commands[0]

        return SequenceNode(commands)

    # ==================================================
    # Logical (&& ||)
    # ==================================================

    def parse_logical(self):

        node = self.parse_background()

        while (
            self.match(TokenType.AND)
            or self.match(TokenType.OR)
        ):

            operator = self.current().type
            self.advance()

            right = self.parse_background()

            if operator == TokenType.AND:
                node = AndNode(
                    left=node,
                    right=right,
                )
            else:
                node = OrNode(
                    left=node,
                    right=right,
                )

        return node

      
    # ==================================================
    # Background (&)
    # ==================================================

    def parse_background(self):

        node = self.parse_pipe()

        if self.match(TokenType.BACKGROUND):

            self.advance()

            return BackgroundNode(
                command=node
            )

        return node


    # ==================================================
    # Pipe (|)
    # ==================================================

    def parse_pipe(self):

        node = self.parse_primary()

        while self.match(TokenType.PIPE):

            self.advance()

            right = self.parse_primary()     

            node = PipeNode(
                left=node,
                right=right,
            )

        return node


    # ===================================================
    # Primary
    # ===================================================
    def parse_primary(self):

        if self.match(TokenType.LPAREN):

            self.advance()

            node = self.parse_sequence()

            self.expect(TokenType.RPAREN)

            return GroupNode(
                command=node
            )

        return self.parse_command()
    
    # ==================================================
    # Command
    # ==================================================
    def parse_command(self):

        command = self.expect(TokenType.WORD).value.lower()

        args = []

        while self.match(TokenType.WORD):
            args.append(self.current().value)
            self.advance()

        # Calculator expressions may contain shell grouping tokens.
        if command == "calc":
            while self.match(TokenType.LPAREN):
                args.append(self.current().value)
                self.advance()

                while not self.match(TokenType.RPAREN):
                    if self.match(TokenType.EOF):
                        raise SyntaxError("Unclosed '(' in calculator expression")

                    args.append(self.current().value)
                    self.advance()

                args.append(self.current().value)
                self.advance()

                while self.match(TokenType.WORD):
                    args.append(self.current().value)
                    self.advance()

        node = CommandNode(
            command=command,
            args=args,
        )

        return self.parse_redirection(node)


    # ==================================================
    # Redirection
    # ==================================================

    def parse_redirection(self, command):

        token = self.current()

        if token.type == TokenType.REDIRECT_OUT:

            self.advance()

            target = self.expect(TokenType.WORD).value

            return RedirectNode(
                command=command,
                operator=RedirectType.OUTPUT,
                target=target,
            )

        if token.type == TokenType.APPEND:

            self.advance()

            target = self.expect(TokenType.WORD).value

            return RedirectNode(
                command=command,
                operator=RedirectType.APPEND,
                target=target,
            )

        if token.type == TokenType.REDIRECT_IN:

            self.advance()

            target = self.expect(TokenType.WORD).value

            return RedirectNode(
                command=command,
                operator=RedirectType.INPUT,
                target=target,
            )

        return command


# ==================================================
# Public API
# ==================================================

def parse(raw_input: str):

    try:

        lexer = Lexer(raw_input)

        tokens = lexer.tokenize()

        parser = Parser(tokens)

        return parser.parse()

    except SyntaxError as e:

        print(f"Parse error: {e}")

        return None