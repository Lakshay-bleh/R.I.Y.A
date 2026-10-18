"""Finding and fetching files: the filesystem tools can read a path you know;
these find the one you don't."""

from __future__ import annotations

import fnmatch
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from riya.tools.builtin.helpers import b, i, make_tool, props, s

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".cache", ".npm", ".cargo",
             "site-packages", "Library", "AppData", "$RECYCLE.BIN", "proc", "sys", "dev"}
TEXT_LIMIT = 1_000_000


def _walk(root: Path, deadline: float):
    for current, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]

        for name in files:
            if time.time() > deadline:
                return

            yield Path(current) / name


def files_search(query: str, root: str = "~", contents: bool = False, limit: int = 30) -> dict:
    base = Path(root).expanduser()

    if not base.is_dir():
        raise ValueError(f"{root} is not a folder")

    limit = max(1, min(int(limit), 100))
    deadline = time.time() + 15
    hits: list[dict] = []

    if contents:
        if shutil.which("rg"):
            done = subprocess.run(["rg", "-n", "-i", "--max-count", "1", "--max-filesize", "1M",
                                   "--no-messages", "-F", query, str(base)],
                                  capture_output=True, text=True, timeout=20)

            for line in done.stdout.splitlines()[:limit]:
                path, _, rest = line.partition(":")
                number, _, text = rest.partition(":")
                hits.append({"path": path, "line": int(number) if number.isdigit() else None, "text": text.strip()[:160]})

            return {"matches": hits}

        needle = query.lower()

        for path in _walk(base, deadline):
            try:
                if path.stat().st_size > TEXT_LIMIT:
                    continue

                for number, line in enumerate(path.read_text("utf-8", errors="ignore").splitlines(), 1):
                    if needle in line.lower():
                        hits.append({"path": str(path), "line": number, "text": line.strip()[:160]})
                        break
            except OSError:
                continue

            if len(hits) >= limit:
                break

        return {"matches": hits}

    pattern = query if any(c in query for c in "*?[") else f"*{query}*"

    for path in _walk(base, deadline):
        if fnmatch.fnmatch(path.name.lower(), pattern.lower()):
            try:
                stat = path.stat()
            except OSError:
                continue

            hits.append({"path": str(path), "size_kb": round(stat.st_size / 1024, 1),
                         "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(stat.st_mtime))})

            if len(hits) >= limit:
                break

    return {"matches": sorted(hits, key=lambda h: h["modified"], reverse=True)}


def files_recent(directory: str = "~/Downloads", count: int = 10) -> list:
    base = Path(directory).expanduser()

    if not base.is_dir():
        raise ValueError(f"{directory} is not a folder")

    entries = []

    for entry in base.iterdir():
        try:
            entries.append((entry.stat().st_mtime, entry))
        except OSError:
            continue

    entries.sort(reverse=True)

    return [{"path": str(p), "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(t)),
             "size_kb": round(p.stat().st_size / 1024, 1) if p.is_file() else None}
            for t, p in entries[:max(1, int(count))]]


def files_download(url: str, destination: str = "") -> dict:
    import requests

    if not re.match(r"https?://", url):
        raise ValueError("url must be http(s)")

    name = Path(url.split("?")[0]).name or "download"
    target = Path(destination).expanduser() if destination else Path.home() / "Downloads" / name

    if target.is_dir():
        target = target / name

    if target.exists():
        raise ValueError(f"{target} already exists; choose another destination.")

    target.parent.mkdir(parents=True, exist_ok=True)
    size = 0

    with requests.get(url, stream=True, timeout=30) as response:
        response.raise_for_status()

        with open(target, "wb") as out:
            for chunk in response.iter_content(65536):
                size += len(chunk)

                if size > 2_000_000_000:
                    out.close()
                    target.unlink(missing_ok=True)
                    raise ValueError("The file is larger than 2 GB; refusing.")

                out.write(chunk)

    return {"saved": str(target), "size_mb": round(size / 1e6, 2)}


def create_file_tools() -> list:
    return [
        make_tool("files.search", "Find files by name (part of it, or a pattern like *.pdf), or by what is "
                  "inside them (contents=true). Skips hidden and system folders.", files_search,
                  props(["query"], query=s("Name part or pattern, or text to find."), root=s("Folder to search (default home)."),
                        contents=b("Search inside files instead of names."), limit=i("Max results.")),
                  risk="safe", category="files", capabilities=("read",)),
        make_tool("files.recent", "List the most recently changed files in a folder (default Downloads).",
                  files_recent, props(directory=s("Folder."), count=i("How many.")), risk="safe",
                  category="files", capabilities=("read",)),
        make_tool("files.download", "Download a file from the internet to disk.", files_download,
                  props(["url"], url=s("http(s) link."), destination=s("Where to save (default Downloads).")),
                  risk="dangerous", category="files", capabilities=("network", "write")),
    ]
