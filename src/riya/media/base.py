"""Shared pieces: plain errors, never-overwrite output names, size words and "this" (the file just talked about)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from riya.paths import riya_home

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".heic"}
VIDEO_EXT = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".flv", ".wmv"}
AUDIO_EXT = {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".opus", ".wma"}
MODEL_EXT = {".stl", ".obj", ".glb", ".gltf", ".ply", ".off", ".3mf", ".fbx", ".blend", ".dae"}
DOC_EXT = {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".csv", ".pptx", ".txt", ".md", ".odt", ".rtf"}
KINDS = {"image": IMAGE_EXT, "picture": IMAGE_EXT, "photo": IMAGE_EXT, "video": VIDEO_EXT, "audio": AUDIO_EXT, "song": AUDIO_EXT,
         "model": MODEL_EXT, "3d": MODEL_EXT, "document": DOC_EXT, "doc": DOC_EXT, "pdf": {".pdf"}, "spreadsheet": {".xlsx", ".xls", ".csv"},
         "archive": {".zip", ".tar", ".gz", ".7z"}, "code": {".py", ".js", ".ts", ".c", ".cpp", ".java", ".go", ".rs", ".sh", ".html", ".css"}}


class MediaError(RuntimeError):
    """Something a person can read: what was tried and why it failed."""


def resolve(path) -> Path:
    return Path(os.path.expandvars(str(path))).expanduser()


def human(size: float) -> str:
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{int(size)} bytes" if unit == "bytes" else f"{size:.1f} {unit}"

        size /= 1024

    return str(size)


def free_name(path: Path) -> Path:
    """A name that does not exist yet: report.pdf, report (2).pdf, ..."""

    if not path.exists():
        return path

    n = 2

    while True:
        candidate = path.with_name(f"{path.stem} ({n}){path.suffix}")

        if not candidate.exists():
            return candidate

        n += 1


def out_path(src: Path, tag: str, ext: str | None = None, dest: str | None = None) -> Path:
    """Where a result goes: next to the source, never over it."""

    if dest:
        target = resolve(dest)

        if target.is_dir():
            target = target / f"{src.stem}-{tag}{ext or src.suffix}"

        return free_name(target)

    return free_name(src.with_name(f"{src.stem}-{tag}{ext or src.suffix}"))


# ---------------------------------------------------------------- "this": the file just talked about

def _recent_file() -> Path:
    return riya_home() / "recent_files.json"


def recent() -> list[str]:
    try:
        return json.loads(_recent_file().read_text(encoding="utf-8"))

    except (OSError, ValueError):
        return []


def note(*paths) -> None:
    """Remember files that were mentioned, opened or created (newest first)."""

    items = [str(Path(p).resolve()) for p in paths if p]
    old = [p for p in recent() if p not in items]

    try:
        _recent_file().write_text(json.dumps((items[::-1] + old)[:30]), encoding="utf-8")

    except OSError:
        pass


def downloads() -> Path:
    return Path.home() / "Downloads"


def newest_in(folder: Path, exts: set[str] | None = None) -> Path | None:
    try:
        files = [f for f in folder.iterdir() if f.is_file() and not f.name.startswith(".") and not f.name.endswith((".part", ".crdownload"))
                 and (exts is None or f.suffix.lower() in exts)]

    except OSError:
        return None

    return max(files, key=lambda f: f.stat().st_mtime, default=None)


THIS_WORDS = {"", "this", "it", "that", "latest", "last", "recent", "the latest", "the last", "this one", "that one", "newest"}


def pick(ref, kind: str | None = None) -> Path:
    """A real path from what was said: a path, or 'this' = the latest file of that kind that was mentioned/created, else the newest in Downloads."""

    text = str(ref or "").strip()

    if text.lower() not in THIS_WORDS:
        path = resolve(text)

        if not path.exists():
            raise MediaError(f"I can't find {text}.")

        return path

    exts = KINDS.get((kind or "").lower())

    for item in recent():
        p = Path(item)

        if p.exists() and (exts is None or p.suffix.lower() in exts):
            return p

    found = newest_in(downloads(), exts)

    if found:
        return found

    raise MediaError("I don't know which file you mean: name it, or put it in Downloads.")


def find_named(name: str, kind: str | None = None) -> Path | None:
    """A bare file name said aloud ("report.pdf"): look in the usual places."""

    exts = KINDS.get((kind or "").lower())
    home = Path.home()

    for folder in (Path.cwd(), home / "Downloads", home / "Documents", home / "Desktop", home / "Pictures", home / "Videos", home):
        p = folder / name

        if p.is_file() and (exts is None or p.suffix.lower() in exts):
            return p

    return None


def run(cmd: list[str], timeout: float = 300, check: bool = True) -> str:
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")

    except FileNotFoundError as error:
        raise MediaError(f"{cmd[0]} is not installed.") from error

    except subprocess.TimeoutExpired as error:
        raise MediaError(f"{cmd[0]} took more than {int(timeout)} seconds and was stopped.") from error

    if check and done.returncode != 0:
        tail = (done.stderr or done.stdout).strip().splitlines()[-3:]

        raise MediaError(" ".join(tail)[:300] or f"{cmd[0]} failed")

    return done.stdout


def which(name: str) -> str | None:
    return shutil.which(name)


def now() -> float:
    return time.time()
