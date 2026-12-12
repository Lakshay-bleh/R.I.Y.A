"""Files and folders: create, read, edit, move, copy, rename, delete to the trash (with undo), search, sizes, duplicates, zip."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
import zipfile
from collections import Counter
from pathlib import Path

from riya.media.base import KINDS, MediaError, free_name, human, note, pick, resolve
from riya.paths import riya_home

TEXT_LIMIT = 20000


class Files:
    def __init__(self, approvals=None):
        self._approvals = approvals

    def _log(self, tool, op, target, before, after, undo):
        try:
            from riya.approvals import approvals

            (self._approvals or approvals()).record_change("files", tool, op, str(target), before, after, undo)

        except Exception:
            pass

    # ------------------------------------------------------------------ trash

    @staticmethod
    def _trash() -> Path:
        path = riya_home() / "trash"
        path.mkdir(parents=True, exist_ok=True)

        return path

    def _stash(self, path: Path, move: bool) -> str:
        """Put a file or folder in the trash (a copy when move=False: the backup of what an edit replaces)."""

        item = uuid.uuid4().hex[:8]
        folder = self._trash() / item
        folder.mkdir()
        target = folder / path.name

        if move:
            shutil.move(str(path), str(target))

        elif path.is_dir():
            shutil.copytree(path, target)

        else:
            shutil.copy2(path, target)

        (folder / "meta.json").write_text(json.dumps({"id": item, "original": str(path), "name": path.name, "time": time.time(),
                                                      "moved": move}), encoding="utf-8")

        return item

    def trash_list(self) -> dict:
        items = []

        for meta in sorted(self._trash().glob("*/meta.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                items.append(json.loads(meta.read_text(encoding="utf-8")))

            except (OSError, ValueError):
                continue

        return {"items": items[:50], "summary": f"{len(items)} item(s) in the RIYA trash." if items else "The RIYA trash is empty."}

    def delete(self, path) -> dict:
        """Move to the trash (never erased); the answer carries the id that brings it back."""

        target = pick(path) if str(path).strip().lower() in {"this", "it", "that"} else resolve(path)

        if not target.exists():
            raise MediaError(f"{target} does not exist.")

        if target in (Path.home(), Path("/"), Path.home().parent) or target == riya_home():
            raise MediaError("I won't delete that folder.")

        item = self._stash(target, True)
        change = self._log("files.delete", "delete", target, str(target), "in trash", {"tool": "files.restore", "arguments": {"id": item}})

        return {"id": item, "path": str(target), "change": change, "message": f"Moved {target.name} to the trash. Say undo, or restore {item}, to get it back."}

    def restore(self, id: str, overwrite: bool = False) -> dict:
        folder = self._trash() / id

        try:
            meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))

        except (OSError, ValueError):
            raise MediaError(f"Nothing in the trash with id {id}.")

        stored = folder / meta["name"]
        original = Path(meta["original"])

        if original.exists() and not overwrite:
            original = free_name(original)

        elif original.exists():
            self._stash(original, True)

        original.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(stored), str(original))
        shutil.rmtree(folder, ignore_errors=True)
        note(original)

        return {"path": str(original), "message": f"Restored {original.name} to {original.parent}."}

    # ------------------------------------------------------------- create / read / edit

    def create(self, path: str, content: str = "") -> dict:
        target = resolve(path)

        if target.exists():
            raise MediaError(f"{target.name} already exists. Pick another name or edit it.")

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        note(target)
        self._log("files.create", "create", target, None, f"{len(content)} characters", {"tool": "files.delete", "arguments": {"path": str(target)}})

        return {"path": str(target), "message": f"Created {target.name}."}

    def mkdir(self, path: str) -> dict:
        target = resolve(path)
        target.mkdir(parents=True, exist_ok=True)

        return {"path": str(target), "message": f"Folder {target.name} is ready."}

    def read(self, path: str, max_chars: int = TEXT_LIMIT) -> dict:
        target = pick(path)

        if target.is_dir():
            return self.describe_folder(str(target))

        raw = target.read_bytes()[: max_chars * 4 + 1]

        if b"\x00" in raw[:2048]:
            raise MediaError(f"{target.name} is not a text file. Try the document, image or video tools.")

        text = raw.decode("utf-8", errors="replace")
        note(target)

        return {"path": str(target), "text": text[:max_chars], "truncated": len(text) > max_chars, "size": human(target.stat().st_size)}

    def edit(self, path: str, find: str, replace: str, replace_original: bool = False) -> dict:
        """Change text in a file. By default the result is a new file next to it and the original stays; replace_original=True changes it in place (the old one goes to the trash first)."""

        source = pick(path)
        text = source.read_text(encoding="utf-8")

        if find not in text:
            raise MediaError(f"I did not find that text in {source.name}.")

        count = text.count(find)
        new = text.replace(find, replace)

        if not replace_original:
            out = free_name(source.with_name(f"{source.stem}-edited{source.suffix}"))
            out.write_text(new, encoding="utf-8")
            note(out)
            self._log("files.edit", "edit", out, str(source), str(out), {"tool": "files.delete", "arguments": {"path": str(out)}})

            return {"path": str(out), "changed": count, "message": f"Changed {count} place(s) and saved it as {out.name}; {source.name} is untouched."}

        backup = self._stash(source, False)
        source.write_text(new, encoding="utf-8")
        note(source)
        self._log("files.edit", "edit", source, str(source), "edited", {"tool": "files.restore", "arguments": {"id": backup, "overwrite": True}})

        return {"path": str(source), "changed": count, "backup": backup, "message": f"Changed {count} place(s) in {source.name}. The old version is kept (restore {backup})."}

    def append(self, path: str, text: str) -> dict:
        target = pick(path)
        backup = self._stash(target, False)

        with open(target, "a", encoding="utf-8") as handle:
            handle.write(text)

        note(target)
        self._log("files.append", "append", target, None, f"+{len(text)} characters", {"tool": "files.restore", "arguments": {"id": backup, "overwrite": True}})

        return {"path": str(target), "backup": backup, "message": f"Added {len(text)} characters to {target.name}."}

    # ------------------------------------------------------------- move / copy / rename

    def move(self, path: str, to: str) -> dict:
        source = pick(path)
        dest = resolve(to)

        if dest.is_dir():
            dest = dest / source.name

        if dest.exists():
            dest = free_name(dest)

        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(dest))
        note(dest)
        self._log("files.move", "move", source, str(source), str(dest), {"tool": "files.move", "arguments": {"path": str(dest), "to": str(source)}})

        return {"path": str(dest), "message": f"Moved {source.name} to {dest.parent}."}

    def copy(self, path: str, to: str) -> dict:
        source = pick(path)
        dest = resolve(to)

        if dest.is_dir():
            dest = dest / source.name

        dest = free_name(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)

        if source.is_dir():
            shutil.copytree(source, dest)

        else:
            shutil.copy2(source, dest)

        note(dest)
        self._log("files.copy", "copy", dest, None, str(dest), {"tool": "files.delete", "arguments": {"path": str(dest)}})

        return {"path": str(dest), "message": f"Copied {source.name} to {dest}."}

    def rename(self, path: str, name: str) -> dict:
        source = pick(path)

        if "/" in name or "\\" in name:
            raise MediaError("A new name has no slashes: use move to change folder.")

        dest = source.with_name(name)

        if dest.exists():
            raise MediaError(f"{name} already exists.")

        source.rename(dest)
        note(dest)
        self._log("files.rename", "rename", source, source.name, name, {"tool": "files.move", "arguments": {"path": str(dest), "to": str(source)}})

        return {"path": str(dest), "message": f"Renamed {source.name} to {name}."}

    # ------------------------------------------------------------------ search / sizes

    def search(self, folder: str = "~", name: str = "", content: str = "", kind: str = "", newer_than_days: float | None = None,
               older_than_days: float | None = None, min_mb: float | None = None, max_mb: float | None = None, limit: int = 30, budget: float = 10) -> dict:
        root = resolve(folder)

        if not root.exists():
            raise MediaError(f"{folder} does not exist.")

        exts = KINDS.get(kind.lower()) if kind else None
        words = [w for w in name.lower().replace("-", " ").replace("_", " ").split() if w]
        needle = re.compile(r"\b" + re.escape(content.lower()) + r"\b") if content else None
        now = time.time()
        deadline = now + budget
        found = []
        scanned = 0
        stopped = False
        skip = {".git", "node_modules", ".cache", ".venv", "__pycache__", ".local", ".npm", ".cargo", ".riya"}

        for dirpath, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in skip and not d.startswith(".")]

            for entry in files:
                path = Path(dirpath) / entry
                scanned += 1

                if scanned > 200000 or time.time() > deadline:
                    stopped = True
                    break

                if exts and path.suffix.lower() not in exts:
                    continue

                label = entry.lower().replace("-", " ").replace("_", " ")

                if words and not all(w in label for w in words):
                    continue

                try:
                    st = path.stat()

                except OSError:
                    continue

                if newer_than_days is not None and now - st.st_mtime > newer_than_days * 86400:
                    continue

                if older_than_days is not None and now - st.st_mtime < older_than_days * 86400:
                    continue

                if min_mb is not None and st.st_size < min_mb * 1048576:
                    continue

                if max_mb is not None and st.st_size > max_mb * 1048576:
                    continue

                if needle and not self._has_text(path, needle):
                    continue

                found.append((st.st_mtime, path, st.st_size))

        found.sort(reverse=True)
        items = [{"path": str(p), "size": human(s), "modified": time.strftime("%Y-%m-%d", time.localtime(m))} for m, p, s in found[:limit]]

        if items:
            note(items[0]["path"])

        said = f"Found {len(found)} file(s); the newest is {items[0]['path']}." if items else "I found nothing like that."

        return {"items": items, "count": len(found), "stopped_early": stopped, "summary": said + (" (I stopped looking after a while.)" if stopped else "")}

    def _has_text(self, path: Path, needle) -> bool:
        if path.stat().st_size > 20_000_000:
            return False

        suffix = path.suffix.lower()

        try:
            if suffix in (".pdf", ".docx", ".xlsx", ".pptx"):
                from riya.media.docs import Docs

                return bool(needle.search(Docs().text(path, 30000).lower()))

            raw = path.read_bytes()

            if b"\x00" in raw[:2048]:
                return False

            return bool(needle.search(raw.decode("utf-8", errors="ignore").lower()))

        except Exception:
            return False

    def folder_size(self, path: str = "~/Downloads") -> dict:
        root = resolve(path)

        if not root.is_dir():
            raise MediaError(f"{path} is not a folder.")

        total, children, count = 0, Counter(), 0

        for dirpath, _dirs, files in os.walk(root):
            for entry in files:
                try:
                    size = (Path(dirpath) / entry).stat().st_size

                except OSError:
                    continue

                total += size
                count += 1
                rel = Path(dirpath).relative_to(root)
                children[rel.parts[0] if rel.parts else entry] += size

        biggest = [{"name": n, "size": human(s)} for n, s in children.most_common(5)]
        extra = f" Biggest: {biggest[0]['name']} ({biggest[0]['size']})." if biggest else ""

        return {"path": str(root), "bytes": total, "files": count, "size": human(total), "biggest": biggest, "summary": f"{root.name or root} is {human(total)} in {count} file(s)." + extra}

    def duplicates(self, folder: str = "~/Downloads", limit: int = 20) -> dict:
        root = resolve(folder)
        by_size: dict[int, list[Path]] = {}

        for dirpath, _dirs, files in os.walk(root):
            for entry in files:
                p = Path(dirpath) / entry

                try:
                    by_size.setdefault(p.stat().st_size, []).append(p)

                except OSError:
                    continue

        groups = []
        wasted = 0

        for size, paths in by_size.items():
            if len(paths) < 2 or size == 0:
                continue

            by_hash: dict[str, list[Path]] = {}

            for p in paths:
                try:
                    digest = hashlib.sha1()

                    with open(p, "rb") as handle:
                        for block in iter(lambda: handle.read(1 << 20), b""):
                            digest.update(block)

                    by_hash.setdefault(digest.hexdigest(), []).append(p)

                except OSError:
                    continue

            for same in by_hash.values():
                if len(same) > 1:
                    groups.append({"size": human(size), "files": [str(p) for p in same]})
                    wasted += size * (len(same) - 1)

        groups.sort(key=lambda g: len(g["files"]), reverse=True)

        return {"groups": groups[:limit], "wasted": human(wasted),
                "summary": f"{len(groups)} set(s) of duplicates, wasting {human(wasted)}." if groups else "No duplicate files."}

    def describe_folder(self, path: str = "~/Downloads") -> dict:
        root = pick(path) if str(path).strip().lower() in {"this", "it"} else resolve(path)

        if not root.is_dir():
            raise MediaError(f"{path} is not a folder.")

        entries = list(root.iterdir())
        folders = [e for e in entries if e.is_dir()]
        files = [e for e in entries if e.is_file()]
        kinds: Counter = Counter()

        for f in files:
            label = next((k for k in ("image", "video", "audio", "document", "model", "archive", "code") if f.suffix.lower() in KINDS[k]), "other")
            kinds[label] += 1

        recent_files = sorted(files, key=lambda f: f.stat().st_mtime, reverse=True)[:5]
        size = sum(f.stat().st_size for f in files)
        parts = ", ".join(f"{n} {k}{'s' if n != 1 else ''}" for k, n in kinds.most_common())

        return {"path": str(root), "folders": len(folders), "files": len(files), "size_here": human(size), "kinds": dict(kinds),
                "newest": [f.name for f in recent_files], "summary": f"{root.name}: {len(folders)} folder(s), {len(files)} file(s) ({parts or 'nothing'}), {human(size)} here. Newest: {', '.join(f.name for f in recent_files[:3]) or 'none'}."}

    # ------------------------------------------------------------------ archives / open

    def zip(self, paths, dest: str = "") -> dict:
        if isinstance(paths, str):
            paths = [paths]

        sources = [pick(p) for p in paths]

        if not sources:
            raise MediaError("Nothing to zip.")

        out = free_name(resolve(dest) if dest else sources[0].with_name((sources[0].stem if len(sources) == 1 else "archive") + ".zip"))

        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
            for source in sources:
                if source.is_dir():
                    for dirpath, _d, files in os.walk(source):
                        for entry in files:
                            full = Path(dirpath) / entry
                            archive.write(full, full.relative_to(source.parent))

                else:
                    archive.write(source, source.name)

        note(out)
        self._log("files.zip", "zip", out, None, str(out), {"tool": "files.delete", "arguments": {"path": str(out)}})

        return {"path": str(out), "size": human(out.stat().st_size), "message": f"Zipped to {out.name} ({human(out.stat().st_size)})."}

    def unzip(self, path: str, to: str = "") -> dict:
        source = pick(path)
        dest = free_name(resolve(to)) if to and not resolve(to).is_dir() else (resolve(to) if to else free_name(source.with_suffix("")))
        dest.mkdir(parents=True, exist_ok=True)

        with zipfile.ZipFile(source) as archive:
            for member in archive.infolist():
                target = (dest / member.filename).resolve()

                if not str(target).startswith(str(dest.resolve())):
                    raise MediaError("That zip tries to write outside its folder; I stopped.")

            archive.extractall(dest)
            count = len(archive.namelist())

        note(dest)
        self._log("files.unzip", "unzip", dest, None, str(dest), {"tool": "files.delete", "arguments": {"path": str(dest)}})

        return {"path": str(dest), "files": count, "message": f"Unzipped {count} item(s) into {dest}."}

    def open(self, path: str) -> dict:
        target = pick(path)

        if sys.platform.startswith("win"):
            os.startfile(str(target))  # noqa: S606

        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(target)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

        note(target)

        return {"path": str(target), "message": f"Opened {target.name}."}
