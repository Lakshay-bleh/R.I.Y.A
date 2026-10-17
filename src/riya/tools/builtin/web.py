"""Web lookup: search and read pages (text only)."""

from __future__ import annotations

from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urlparse

from riya.tools.builtin.helpers import i, make_tool, props, s

USER_AGENT = "Mozilla/5.0 (compatible; RIYA/1.0)"
_SKIP = {"script", "style", "noscript", "svg", "head", "nav", "footer", "form"}


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title = ""
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        elif tag in _SKIP:
            self._skip += 1
        elif tag in ("p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag in _SKIP and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip and data.strip():
            self.parts.append(data.strip() + " ")


def html_to_text(html: str) -> tuple[str, str]:
    parser = _TextExtractor()
    parser.feed(html)
    lines = [" ".join(line.split()) for line in "".join(parser.parts).splitlines()]

    return parser.title.strip(), "\n".join(line for line in lines if line)


def _get(url: str, **kwargs):
    import requests

    response = requests.get(
        url, headers={"User-Agent": USER_AGENT}, timeout=15, **kwargs
    )
    response.raise_for_status()

    return response


def web_fetch(url: str, max_chars: int = 8000) -> dict:
    if urlparse(url).scheme not in ("http", "https"):
        raise ValueError("Only http and https URLs can be fetched.")

    response = _get(url)
    kind = response.headers.get("content-type", "")

    if "html" in kind or not kind:
        title, text = html_to_text(response.text)
    else:
        title, text = "", response.text

    return {
        "url": url,
        "title": title,
        "text": text[:max_chars],
        "truncated": len(text) > max_chars,
    }


class _ResultParser(HTMLParser):
    """Parses DuckDuckGo's no-JavaScript results page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.results: list[dict] = []
        self._field = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()

        if tag == "a" and "result__a" in classes:
            href = attributes.get("href", "")
            target = parse_qs(urlparse(href).query).get("uddg")
            url = unquote(target[0]) if target else href
            self.results.append({"title": "", "url": url, "snippet": ""})
            self._field = "title"
        elif tag == "a" and "result__snippet" in classes and self.results:
            self._field = "snippet"

    def handle_endtag(self, tag):
        if tag == "a":
            self._field = None

    def handle_data(self, data):
        if self._field and self.results:
            self.results[-1][self._field] += data


def web_search(query: str, limit: int = 5) -> list:
    import requests

    response = requests.post(
        "https://html.duckduckgo.com/html/",
        data={"q": query},
        headers={"User-Agent": USER_AGENT},
        timeout=15,
    )
    response.raise_for_status()

    parser = _ResultParser()
    parser.feed(response.text)

    return [
        {k: " ".join(v.split()) for k, v in result.items()}
        for result in parser.results[: int(limit)]
    ]


def create_web_tools() -> list:
    return [
        make_tool(
            "web.search", "Search the web and return titles, links and snippets.",
            web_search,
            props(["query"], query=s("What to search for."), limit=i("Max results (default 5).")),
            risk="low", category="web", capabilities=("network", "read"),
        ),
        make_tool(
            "web.fetch", "Fetch a web page and return its readable text.",
            web_fetch,
            props(["url"], url=s("http(s) URL."), max_chars=i("Max characters (default 8000).")),
            risk="low", category="web", capabilities=("network", "read"),
        ),
    ]
