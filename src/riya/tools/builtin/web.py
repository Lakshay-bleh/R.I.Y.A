"""web.search and web.read: the agent's way onto the internet (see riya.web)."""

from __future__ import annotations

from riya.tools.definition import Tool


def _meta(description: str, output: str) -> dict:
    return {
        "version": "1.0.0",
        "author": "RIYA",
        "category": "web",
        "tags": ["builtin", "web", "internet"],
        "capabilities": ["network", "read"],
        "input_description": description,
        "output_description": output,
        "risk": "safe",
    }


def web_search(query: str, limit: int = 5) -> dict:
    from riya import web

    try:
        results = web.search(query, max(1, min(int(limit), 10)))

    except web.WebError as error:
        return {"ok": False, "message": str(error), "results": []}

    return {"ok": True, "results": [r.to_dict() for r in results]}


def web_read(url: str, max_chars: int = 4000) -> dict:
    from riya import web

    try:
        return {"ok": True, **web.read(url, max(500, min(int(max_chars), 20000)))}

    except web.WebError as error:
        return {"ok": False, "message": str(error)}


def create_web_tools() -> list[Tool]:
    return [
        Tool(
            name="web.search",
            description="Search the internet for fresh or factual information (news, prices, people, results). Returns titles, links, sites and snippets.",
            handler=web_search,
            input_schema={"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["query"]},
            metadata=_meta("What to search for.", "Results with title, url, site and snippet."),
        ),
        Tool(
            name="web.read",
            description="Open a web page and return its readable text (cut to max_chars). Use after web.search to read a result.",
            handler=web_read,
            input_schema={"type": "object", "properties": {"url": {"type": "string"}, "max_chars": {"type": "integer"}}, "required": ["url"]},
            metadata=_meta("An http(s) address.", "The page's title, site and readable text."),
        ),
    ]
