from jarvis.core.tokens import Token, TokenType


SPECIAL_CHARS = "|&;><()"


class Lexer:
    """
    Converts raw input into a list of tokens.
    """

    def __init__(self, text: str):
        self.text = text
        self.position = 0
        self.length = len(text)

    # --------------------------------------------------
    # Cursor helpers
    # --------------------------------------------------

    def current(self):
        if self.position >= self.length:
            return None
        return self.text[self.position]

    def peek(self):
        if self.position + 1 >= self.length:
            return None
        return self.text[self.position + 1]

    def advance(self):
        self.position += 1

    # --------------------------------------------------
    # Helpers
    # --------------------------------------------------

    def emit(self, tokens, token_type, value):
        tokens.append(Token(token_type, value))

    def skip_whitespace(self):
        while self.current() is not None and self.current().isspace():
            self.advance()

    # --------------------------------------------------
    # Readers
    # --------------------------------------------------

    def read_word(self):
        start = self.position

        while (
            self.current() is not None
            and not self.current().isspace()
            and self.current() not in SPECIAL_CHARS
        ):
            self.advance()

        return self.text[start:self.position]

    def read_operator(self, tokens):

        ch = self.current()

        # ---------- && / & ----------
        if ch == "&":

            if self.peek() == "&":
                self.emit(tokens, TokenType.AND, "&&")
                self.advance()
                self.advance()
                return

            self.emit(tokens, TokenType.BACKGROUND, "&")
            self.advance()
            return

        # ---------- || ----------
        if ch == "|":

            if self.peek() == "|":
                self.emit(tokens, TokenType.OR, "||")
                self.advance()
                self.advance()
                return

            self.emit(tokens, TokenType.PIPE, "|")
            self.advance()
            return

        # ---------- ; ----------
        if ch == ";":
            self.emit(tokens, TokenType.SEMICOLON, ";")
            self.advance()
            return

        # ---------- >> ----------
        if ch == ">":

            if self.peek() == ">":
                self.emit(tokens, TokenType.APPEND, ">>")
                self.advance()
                self.advance()
                return

            self.emit(tokens, TokenType.REDIRECT_OUT, ">")
            self.advance()
            return

        # ---------- < ----------
        if ch == "<":
            self.emit(tokens, TokenType.REDIRECT_IN, "<")
            self.advance()
            return

        # ---------- ( ----------
        if ch == "(":
            self.emit(tokens, TokenType.LPAREN, "(")
            self.advance()
            return

        # ---------- ) ----------
        if ch == ")":
            self.emit(tokens, TokenType.RPAREN, ")")
            self.advance()
            return

        raise SyntaxError(f"Unexpected character '{ch}'")

    # --------------------------------------------------
    # Main Lexer
    # --------------------------------------------------

    def tokenize(self):

        tokens = []

        while self.current() is not None:

            self.skip_whitespace()

            if self.current() is None:
                break

            ch = self.current()

            # Word
            if ch not in SPECIAL_CHARS:
                self.emit(
                    tokens,
                    TokenType.WORD,
                    self.read_word(),
                )
                continue

            # Operator
            self.read_operator(tokens)

        self.emit(tokens, TokenType.EOF, "")

        return tokens