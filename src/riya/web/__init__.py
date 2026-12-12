"""The internet, for questions that need fresh or factual answers.

search(): DuckDuckGo (no key; the lite page, then the html page), Wikipedia for
encyclopedic questions, and Brave or SearXNG when configured (`config web.brave_key`,
`config web.searxng_url`). read(): fetch one page and keep its readable text.

Reaching the internet is the user's own request, so these run even though RIYA is
local-first, but never in offline mode: then they refuse with a plain message.
"""

from __future__ import annotations

import html
import ipaddress
import re
import socket
import time
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from urllib.parse import parse_qs, quote, unquote, urlparse

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
# Wikimedia asks tools to say who they are (a browser-like name is refused with 429)
WIKI_AGENT = "RIYA/1.5 (personal voice assistant; https://github.com/Lakshay-bleh/R.I.Y.A)"
OFFLINE_MESSAGE = "I'm in offline mode, so I can't use the internet. Turn offline mode off to let me search."
MAX_PAGE_BYTES = 2_000_000
READ_CHARS = 6000


class WebError(RuntimeError):
    """The web could not answer (offline, unreachable, nothing found): the message is safe to say aloud."""


@dataclass
class Result:
    title: str
    url: str
    snippet: str = ""
    engine: str = ""

    @property
    def site(self) -> str:
        return site_name(self.url)

    def to_dict(self) -> dict:
        return {**asdict(self), "site": self.site}


def site_name(url: str) -> str:
    """https://en.wikipedia.org/wiki/X -> wikipedia.org; https://www.bbc.co.uk/news -> bbc.co.uk."""

    host = (urlparse(url).hostname or "").lower()

    for prefix in ("www.", "m.", "en.", "mobile."):
        if host.startswith(prefix) and host.count(".") > 1:
            host = host[len(prefix):]

    return host


def _setting(key: str) -> str:
    try:
        from riya.core.config import config

        return str(config.get(key) or "")

    except Exception:
        return ""


def check_online() -> None:
    from riya.local import policy

    if policy.is_offline():
        raise WebError(OFFLINE_MESSAGE)


def _get(url: str, params=None, timeout: float = 6.0, getter=None):
    """One GET with the guard opened for it (the user asked for the internet)."""

    from riya.local import policy

    check_online()

    if getter is not None:
        return getter(url, params=params)

    agent = WIKI_AGENT if "wikipedia.org" in url else USER_AGENT

    with policy.allow_network():
        return _session().get(url, params=params, headers={"User-Agent": agent, "Accept-Language": "en-IN,en;q=0.9"}, timeout=timeout)


_shared = {}


def _session():
    """One connection pool, so the second request to a site skips the handshake."""

    if "session" not in _shared:
        import requests

        _shared["session"] = requests.Session()
        _shared["session"].mount("https://", requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=8))

    return _shared["session"]


# ------------------------------------------------------------------------------- search


class _Links(HTMLParser):
    """Pull result links and snippets out of DuckDuckGo's lite and html pages."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.results: list[Result] = []
        self._in: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        klass = attrs.get("class") or ""

        if tag == "a" and ("result-link" in klass or "result__a" in klass):
            self.results.append(Result("", _ddg_target(attrs.get("href") or ""), engine="duckduckgo"))
            self._in, self._text = "title", []

        elif ("result-snippet" in klass or "result__snippet" in klass) and self.results:
            self._in, self._text = "snippet", []

    def handle_endtag(self, tag):
        if self._in == "title" and tag == "a":
            self.results[-1].title = _squash("".join(self._text))
            self._in = None

        elif self._in == "snippet" and tag in ("td", "a", "div"):
            self.results[-1].snippet = _squash("".join(self._text))
            self._in = None

    def handle_data(self, data):
        if self._in:
            self._text.append(data)


def _ddg_target(href: str) -> str:
    """DuckDuckGo wraps links as //duckduckgo.com/l/?uddg=<real url>."""

    if "uddg=" in href:
        return unquote(parse_qs(urlparse(href if "//" in href else "https:" + href).query).get("uddg", [""])[0])

    return "https:" + href if href.startswith("//") else href


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(text or "")).strip()


def _useful(results: list[Result], limit: int) -> list[Result]:
    seen, kept = set(), []

    for result in results:
        if not result.url.startswith(("http://", "https://")) or "duckduckgo.com/y.js" in result.url or result.url in seen:
            continue  # ads and repeats

        seen.add(result.url)
        kept.append(result)

    return kept[:limit]


_resting: dict[str, float] = {}  # engine -> until when it is left alone (it refused us)
REST_SECONDS = 600


def _rest(engine: str, clock=time.monotonic) -> bool:
    return _resting.get(engine, 0.0) > clock()


def duckduckgo(query: str, limit: int = 5, getter=None, clock=time.monotonic) -> list[Result]:
    if _rest("duckduckgo", clock):
        return []

    for url in ("https://lite.duckduckgo.com/lite/", "https://html.duckduckgo.com/html/"):
        try:
            response = _get(url, params={"q": query}, getter=getter)

        except WebError:
            raise

        except Exception:
            continue

        if getattr(response, "status_code", 200) != 200:
            _resting["duckduckgo"] = clock() + REST_SECONDS  # 202 is its "are you a robot" page: try again later
            return []

        parser = _Links()
        parser.feed(response.text)
        found = _useful(parser.results, limit)

        if found:
            return found

    return []


def news(query: str, limit: int = 5, getter=None) -> list[Result]:
    """Headlines from Google News RSS (no key): the freshest source for "who won", "latest", "price of"."""

    import xml.etree.ElementTree as ElementTree

    try:
        response = _get("https://news.google.com/rss/search", params={"q": query, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"}, getter=getter)
        items = list(ElementTree.fromstring(response.text.encode("utf-8")).iter("item"))

    except WebError:
        raise

    except Exception:
        return []

    results = []

    for item in items[:limit]:
        source = item.find("source")
        title = _squash(item.findtext("title", ""))
        name = _squash(source.text if source is not None else "")
        when = (item.findtext("pubDate", "") or "")[:16]
        # the headline is the answer; the link is a news.google.com redirect, so the source's own site is shown
        url = (source.get("url") if source is not None else "") or item.findtext("link", "")
        results.append(Result(title.removesuffix(" - " + name) if name else title, url, f"{when}: {title}".strip(": "), "news"))

    return results


def wikipedia(query: str, limit: int = 3, getter=None, lang: str = "en") -> list[Result]:
    """Wikipedia's own search, with each article's summary as the snippet."""

    try:
        hits = _get(f"https://{lang}.wikipedia.org/w/api.php", params={"action": "query", "list": "search", "srsearch": query,
                                                                         "srlimit": limit, "format": "json"}, getter=getter).json()
    except WebError:
        raise

    except Exception:
        return []

    results = []

    for hit in (hits.get("query") or {}).get("search", [])[:limit]:
        title = hit.get("title", "")
        snippet = _squash(re.sub(r"<[^>]+>", "", hit.get("snippet", "")))
        results.append(Result(title, f"https://{lang}.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}", snippet, "wikipedia"))

    return results


def wikipedia_summary(title: str, getter=None, lang: str = "en") -> str:
    try:
        data = _get(f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{quote(title.replace(' ', '_'), safe='')}", getter=getter).json()

    except WebError:
        raise

    except Exception:
        return ""

    return _squash(data.get("extract", ""))


def brave(query: str, key: str, limit: int = 5, getter=None) -> list[Result]:
    from riya.local import policy

    check_online()

    if getter is not None:
        data = getter("https://api.search.brave.com/res/v1/web/search", params={"q": query, "count": limit}).json()
    else:
        with policy.allow_network():
            data = _session().get("https://api.search.brave.com/res/v1/web/search", params={"q": query, "count": limit},
                                headers={"X-Subscription-Token": key, "Accept": "application/json"}, timeout=6).json()

    return [Result(r.get("title", ""), r.get("url", ""), _squash(re.sub(r"<[^>]+>", "", r.get("description", ""))), "brave")
            for r in (data.get("web") or {}).get("results", [])[:limit]]


def searxng(query: str, base: str, limit: int = 5, getter=None) -> list[Result]:
    data = _get(base.rstrip("/") + "/search", params={"q": query, "format": "json"}, getter=getter).json()

    return [Result(r.get("title", ""), r.get("url", ""), _squash(r.get("content", "")), "searxng") for r in data.get("results", [])[:limit]]


ENCYCLOPEDIC = re.compile(r"^(?:who (?:is|was|were)|what (?:is|are|was|were) (?:a |an |the )?|tell me about|define|explain|where is|history of)\b", re.I)


FRESH = re.compile(r"\b(?:news|latest|today|todays|today's|yesterday|tonight|this week|right now|currently|current|score|won|wins|win|"
                   r"price|prices|rate|stock|share price|result|results|election|match|update|updates|recent|recently|just)\b", re.I)


QUESTION_WORDS = re.compile(r"^(?:(?:please|can you|could you|tell me|search(?: the web)?(?: for)?|look up|google|find(?: out)?)\s+)*"
                            r"(?:(?:who|what|which|where|when)(?:'s| is| are| was| were)?\s+)?(?:the\s+|a\s+|an\s+)?", re.I)


def topic(query: str) -> str:
    """"Who is the prime minister of India?" -> "prime minister of India" (what an encyclopedia is searched for)."""

    cleaned = QUESTION_WORDS.sub("", query.strip().rstrip("?.! ")).strip()

    return cleaned or query


def _safely(engine) -> list[Result]:
    try:
        return engine()

    except WebError:
        raise

    except Exception:
        return []


def search(query: str, limit: int = 5, getter=None, wiki: bool | None = None, fresh: bool | None = None) -> list[Result]:
    """Results for a query, best engine first, engines asked at the same time.

    Order: a configured Brave key or SearXNG, then DuckDuckGo; Wikipedia's article first for encyclopedic
    questions; news headlines first for fresh ones. Raises WebError when offline or nothing answers."""

    from concurrent.futures import ThreadPoolExecutor

    query = (query or "").strip()

    if not query:
        raise WebError("What should I search for?")

    check_online()
    key, base = _setting("web.brave_key"), _setting("web.searxng_url")
    wiki = bool(ENCYCLOPEDIC.match(query)) if wiki is None else wiki
    fresh = bool(FRESH.search(query)) if fresh is None else fresh
    engines = {"web": lambda: (key and _safely(lambda: brave(query, key, limit, getter))) or (base and _safely(lambda: searxng(query, base, limit, getter)))
               or duckduckgo(query, limit, getter),
               "wiki": lambda: wikipedia(topic(query), 2, getter),
               "news": lambda: news(query, 3, getter)}

    with ThreadPoolExecutor(3) as pool:
        futures = {name: pool.submit(_safely, engine) for name, engine in engines.items()}
        found = {name: future.result() for name, future in futures.items()}

    results = found["web"]

    if fresh or not results:
        results = found["news"] + results

    if wiki or not results:
        # the encyclopedia's article first (moved up if the web results already had it)
        article = found["wiki"][:1]
        results = article + [r for r in results if r.url not in {a.url for a in article}]

    if not results:
        raise WebError(f"I searched the web for {query if len(query) < 60 else 'that'} but found nothing.")

    return results[:limit]


# ------------------------------------------------------------------------------- read


SKIP_TAGS = {"script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg", "button", "iframe", "figure", "select"}
BLOCK_TAGS = {"p", "div", "li", "br", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article", "main", "td", "blockquote", "dd", "dt"}


class _Readable(HTMLParser):
    """Visible text in reading order, with page furniture (menus, scripts, footers) left out."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.parts: list[str] = []
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in SKIP_TAGS:
            self.skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_startendtag(self, tag, attrs):
        if tag == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS and self.skip:
            self.skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self.skip:
            self.parts.append(data)


def readable_text(page: str) -> tuple[str, str]:
    """(title, text) of an HTML page: short menu-like lines dropped, whitespace tidied."""

    parser = _Readable()

    try:
        parser.feed(page)
    except Exception:
        pass

    lines = [re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in "".join(parser.parts).split("\n")]
    # keep sentences, drop menu items and buttons ("Home", "Sign in", "Share")
    kept = [line for line in lines if len(line) >= 40 or (len(line.split()) >= 5 and line[-1:] in ".?!:")]

    return _squash(parser.title), "\n".join(kept)


def _public(url: str, resolve=socket.getaddrinfo) -> None:
    """Only public web addresses: never this machine or the local network (a page cannot steer RIYA inward)."""

    parts = urlparse(url)

    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise WebError("I can only read web pages (http or https addresses).")

    try:
        addresses = {info[4][0] for info in resolve(parts.hostname, None)}

    except OSError as error:
        raise WebError(f"I could not find {parts.hostname}.") from error

    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])

        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            raise WebError("That address is on this computer or the local network, so I won't read it as a web page.")


def read(url: str, max_chars: int = READ_CHARS, getter=None, resolve=socket.getaddrinfo) -> dict:
    """The readable text of one page, cut to max_chars: {"url", "site", "title", "text", "truncated"}."""

    check_online()
    _public(url, resolve)

    if "wikipedia.org/wiki/" in url:
        summary = wikipedia_summary(unquote(url.rsplit("/wiki/", 1)[1]), getter, lang=(urlparse(url).hostname or "en").split(".")[0])

        if summary:
            return {"url": url, "site": site_name(url), "title": unquote(url.rsplit("/", 1)[1]).replace("_", " "), "text": summary[:max_chars],
                    "truncated": len(summary) > max_chars}

    try:
        response = _get(url, getter=getter, timeout=8.0)

    except WebError:
        raise

    except Exception as error:
        raise WebError(f"I could not open {site_name(url)}.") from error

    kind = (getattr(response, "headers", {}) or {}).get("Content-Type", "text/html")

    if "html" not in kind and "text" not in kind:
        raise WebError(f"{site_name(url)} sent a file ({kind.split(';')[0]}), not a page I can read.")

    page = response.text[:MAX_PAGE_BYTES]
    title, text = readable_text(page) if "html" in kind else ("", page)

    return {"url": url, "site": site_name(url), "title": title, "text": text[:max_chars], "truncated": len(text) > max_chars}


__all__ = ["OFFLINE_MESSAGE", "Result", "WebError", "news", "check_online", "duckduckgo", "read", "readable_text", "search", "site_name",
           "wikipedia", "wikipedia_summary"]
