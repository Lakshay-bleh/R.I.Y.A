"""Starter templates for tools you add yourself: `riya tools new <name> [--basic|--api|--file]`.

Each template is (code, properties, network, changes_system). `code` must define `run(**kwargs)` taking the
schema arguments, and may define `test()` (kept offline so scaffolding always passes). Edit the file it creates.
"""

from __future__ import annotations

BASIC = '''
def run(name="world"):
    """A tool RIYA can call. The keyword arguments come from the schema; return anything JSON-able."""
    return {"message": f"Hello, {name}!"}


def test():
    assert run(name="Lakshay")["message"] == "Hello, Lakshay!"
'''

API = '''
import json
import urllib.parse
import urllib.request


def run(query="", base="https://api.example.com/search", token=""):
    """Call a REST API and return its JSON. Change `base`, and add params/headers your API needs."""
    url = base + "?" + urllib.parse.urlencode({"q": query})
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, headers=headers)              # for POST: data=json.dumps({...}).encode()
    with urllib.request.urlopen(req, timeout=15) as resp:
        return {"status": resp.status, "data": json.loads(resp.read().decode())}


def test():
    # kept offline so `riya tools new` always succeeds; the real call happens when you run it for real
    assert callable(run)
'''

FILE = '''
from pathlib import Path


def run(path="~/Downloads"):
    """Read something from the computer and return data. Reads are always allowed in the sandbox."""
    folder = Path(path).expanduser()
    if not folder.is_dir():
        return {"error": f"{folder} is not a folder"}
    return {"path": str(folder), "items": sorted(p.name for p in folder.iterdir())[:50]}


def test():
    out = run(path="~")
    assert "items" in out or "error" in out
'''

TEMPLATES = {
    "basic": (BASIC, {"name": {"type": "string", "description": "who to greet"}}, False, False),
    "api": (API, {"query": {"type": "string", "description": "what to search or send"},
                  "base": {"type": "string", "description": "the API endpoint URL"},
                  "token": {"type": "string", "description": "optional bearer token"}}, True, False),
    "file": (FILE, {"path": {"type": "string", "description": "a file or folder path"}}, False, False),
}
