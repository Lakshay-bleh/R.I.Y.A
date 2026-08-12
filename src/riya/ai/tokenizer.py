import re

_TOKEN_PATTERN = re.compile(r"\w+|[^\s\w]", re.UNICODE)


def tokenize(text: str) -> list[str]:
    if text is None:
        return []

    return _TOKEN_PATTERN.findall(text)


def count_tokens(text: str) -> int:
    return len(tokenize(text))


def truncate(text: str, max_tokens: int) -> str:
    tokens = tokenize(text)

    if len(tokens) <= max_tokens:
        return text

    truncated = tokens[-max_tokens:]
    return " ".join(truncated)
