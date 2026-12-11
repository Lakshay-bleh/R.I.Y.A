"""A local index of your files: `riya index <folder>`, `riya ask "..."`.

Text files are cut into overlapping chunks and stored in
~/.riya/index/<name>.json. Search uses Ollama embeddings when available and
TF-IDF otherwise. Answers come from the local chat model; nothing leaves
the machine.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from riya.local.embeddings import OllamaEmbedder, cosine_dense, tfidf_scores
from riya.local.ollama import OllamaError
from riya.paths import riya_home

TEXT_EXT = {".txt", ".md", ".rst", ".py", ".js", ".ts", ".json", ".csv", ".log", ".html", ".htm", ".yml", ".yaml",
            ".toml", ".ini", ".cfg", ".c", ".h", ".cpp", ".java", ".go", ".rs", ".sh", ".tex"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".cache"}
MAX_FILE_BYTES = 1_000_000
CHUNK = 800
OVERLAP = 100

ANSWER_PROMPT = (
    "Answer the question using ONLY the excerpts from the user's files below. "
    "Name the file you used. If the excerpts do not contain the answer, say you could not find it.\n\n{context}"
)


def chunk_text(text: str, size: int = CHUNK, overlap: int = OVERLAP) -> list[str]:
    text = re.sub(r"\n{3,}", "\n\n", text.strip())

    if len(text) <= size:
        return [text] if text else []

    chunks, start = [], 0

    while start < len(text):
        end = min(len(text), start + size)

        if end < len(text):
            cut = max(text.rfind("\n\n", start, end), text.rfind(". ", start, end))

            if cut > start + size // 2:
                end = cut + 1

        chunks.append(text[start:end].strip())

        if end >= len(text):
            break

        start = max(end - overlap, start + 1)

    return [c for c in chunks if c]


def strip_html(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(script|style).*?</\1>", " ", text)))


class FileIndex:
    def __init__(self, name: str = "default", embedder: OllamaEmbedder | None = None, path: Path | None = None):
        self.name = name
        self.embedder = embedder
        self.path = path or riya_home() / "index" / f"{name}.json"
        self.data = {"files": {}, "chunks": [], "dense": False}

        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))

            except (OSError, ValueError):
                pass

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data), encoding="utf-8")

    def _files(self, root: Path):
        for folder, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]

            for name in names:
                path = Path(folder) / name

                if path.suffix.lower() in TEXT_EXT and not name.startswith("."):
                    try:
                        if path.stat().st_size <= MAX_FILE_BYTES:
                            yield path

                    except OSError:
                        continue

    def add_folder(self, folder: str, max_files: int = 2000) -> dict:
        root = Path(folder).expanduser().resolve()

        if not root.is_dir():
            raise FileNotFoundError(f"{folder} is not a folder")

        seen, added, skipped = set(), 0, 0
        new_chunks = []

        for path in list(self._files(root))[:max_files]:
            key = str(path)
            seen.add(key)
            mtime = path.stat().st_mtime

            if self.data["files"].get(key) == mtime:
                skipped += 1
                continue

            try:
                text = path.read_text(encoding="utf-8", errors="replace")

            except OSError:
                continue

            if path.suffix.lower() in (".html", ".htm"):
                text = strip_html(text)

            self.data["chunks"] = [c for c in self.data["chunks"] if c["path"] != key]
            new_chunks += [{"path": key, "text": piece} for piece in chunk_text(text)]
            self.data["files"][key] = mtime
            added += 1

        # forget files that disappeared from this folder
        prefix = str(root)

        for key in [k for k in self.data["files"] if k.startswith(prefix) and k not in seen]:
            del self.data["files"][key]
            self.data["chunks"] = [c for c in self.data["chunks"] if c["path"] != key]

        if new_chunks:
            self._embed(new_chunks)
            self.data["chunks"].extend(new_chunks)

        self._save()

        return {"files": added, "unchanged": skipped, "chunks": len(self.data["chunks"]),
                "mode": "embeddings" if self.data.get("dense") else "tfidf"}

    def _embed(self, chunks: list[dict]) -> None:
        if self.embedder is not None:
            try:
                vectors = self.embedder.embed([c["text"] for c in chunks])

                for chunk, vec in zip(chunks, vectors):
                    chunk["vec"] = [round(x, 5) for x in vec]

                self.data["dense"] = True

                return

            except (OllamaError, KeyError, IndexError):
                pass

        self.data["dense"] = False

    def search(self, query: str, k: int = 4) -> list[dict]:
        chunks = self.data["chunks"]

        if not chunks:
            return []

        scores = None

        if self.data.get("dense") and self.embedder is not None and all("vec" in c for c in chunks):
            try:
                q = self.embedder.embed([query])[0]
                scores = [cosine_dense(q, c["vec"]) for c in chunks]

            except (OllamaError, KeyError, IndexError):
                scores = None

        if scores is None:
            scores = tfidf_scores(query, [c["text"] for c in chunks])

        top = sorted(range(len(chunks)), key=lambda i: scores[i], reverse=True)[:k]

        return [{"path": chunks[i]["path"], "text": chunks[i]["text"], "score": round(scores[i], 3)}
                for i in top if scores[i] > 0]

    def ask(self, question: str, chat, k: int = 4) -> dict:
        """Answer from the files. `chat(messages) -> str` is the local model."""

        hits = self.search(question, k)

        if not hits:
            return {"answer": "I could not find anything about that in the indexed files.", "sources": []}

        context = "\n\n".join(f"[{h['path']}]\n{h['text']}" for h in hits)
        answer = chat([{"role": "system", "content": ANSWER_PROMPT.format(context=context)},
                       {"role": "user", "content": question}])

        # Only name files that scored close to the best match; weak hits
        # went into the context but were not what answered.
        best = hits[0]["score"]

        return {"answer": answer.strip(), "sources": sorted({h["path"] for h in hits if h["score"] >= 0.75 * best})}
