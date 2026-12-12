"""A small Ollama client (plain HTTP) plus install and start helpers."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time

from riya.local.hardware import Machine

INSTALL_SCRIPT = "https://ollama.com/install.sh"


class OllamaError(RuntimeError):
    pass


def base_url() -> str:
    host = os.environ.get("OLLAMA_HOST", "").strip()

    if host:
        return (host if host.startswith("http") else f"http://{host}").rstrip("/")

    return "http://localhost:11434"


class OllamaClient:
    def __init__(self, base: str | None = None, session=None, timeout: float = 300.0):
        self.base = (base or base_url()).rstrip("/")
        self._session = session
        self.timeout = timeout

    @property
    def session(self):
        if self._session is None:
            import requests

            self._session = requests.Session()

        return self._session

    def _post(self, path: str, body: dict, timeout: float | None = None) -> dict:
        try:
            response = self.session.post(self.base + path, json=body, timeout=timeout or self.timeout)

        except Exception as error:
            raise OllamaError(f"Could not reach Ollama at {self.base}: {error}") from error

        if response.status_code >= 400:
            raise OllamaError(f"Ollama {response.status_code}: {response.text[:200]}")

        return response.json()

    def running(self) -> bool:
        try:
            return self.session.get(self.base + "/api/tags", timeout=1.5).status_code == 200

        except Exception:
            return False

    def models(self) -> list[dict]:
        try:
            response = self.session.get(self.base + "/api/tags", timeout=5)

            return [
                {"name": m["name"], "size_gb": round(m.get("size", 0) / 1024 ** 3, 2)}
                for m in response.json().get("models", [])
            ]

        except Exception:
            return []

    def has(self, name: str) -> bool:
        wanted = name if ":" in name else name + ":latest"

        return any(m["name"] in (name, wanted) for m in self.models())

    def chat(self, model: str, messages: list[dict], fmt=None, options=None, images=None,
             timeout: float | None = None, keep_alive: str = "10m") -> dict:
        body = {
            "model": model,
            "messages": messages,
            "stream": False,
            "think": False,
            "keep_alive": keep_alive,
            "options": options or {},
        }

        if fmt is not None:
            body["format"] = fmt

        if images:
            body["messages"] = [dict(m) for m in messages]
            body["messages"][-1]["images"] = images

        return self._post("/api/chat", body, timeout)

    def chat_stream(self, model: str, messages: list[dict], options=None, timeout: float | None = None, keep_alive: str = "10m"):
        """The reply piece by piece as the model writes it (so it can be shown and spoken before it is finished)."""

        import json

        body = {"model": model, "messages": messages, "stream": True, "think": False, "keep_alive": keep_alive, "options": options or {}}

        try:
            response = self.session.post(self.base + "/api/chat", json=body, stream=True, timeout=(5, timeout or self.timeout))

        except Exception as error:
            raise OllamaError(f"Could not reach Ollama at {self.base}: {error}") from error

        with response:
            if response.status_code >= 400:
                raise OllamaError(f"Ollama {response.status_code}: {response.text[:200]}")

            for line in response.iter_lines():
                if not line:
                    continue

                data = json.loads(line)

                if data.get("error"):
                    raise OllamaError(str(data["error"]))

                piece = (data.get("message") or {}).get("content") or ""

                if piece:
                    yield piece

                if data.get("done"):
                    return

    def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        # On the processor: it is quick there (0.1 s for a sentence), and on a small graphics card it pushed part of
        # the answer model off it, which made every spoken answer several times slower.
        data = self._post("/api/embed", {"model": model, "input": texts, "keep_alive": "30m", "options": {"num_gpu": 0}}, 120)

        return data["embeddings"]

    def pull(self, name: str, progress=None) -> None:
        """Download a model, calling progress(status, completed, total)."""

        try:
            response = self.session.post(
                self.base + "/api/pull", json={"name": name, "stream": True}, stream=True, timeout=(10, 3600)
            )

        except Exception as error:
            raise OllamaError(f"Could not reach Ollama at {self.base}: {error}") from error

        if response.status_code >= 400:
            raise OllamaError(f"Ollama {response.status_code}: {response.text[:200]}")

        for line in response.iter_lines():
            if not line:
                continue

            event = json.loads(line)

            if "error" in event:
                raise OllamaError(event["error"])

            if progress:
                progress(event.get("status", ""), event.get("completed", 0), event.get("total", 0))


# ------------------------------------------------------------ install


def find_binary(which=shutil.which, exists=os.path.exists, system=None) -> str | None:
    found = which("ollama")

    if found:
        return found

    import platform

    system = system or platform.system()
    candidates = {
        "Windows": [os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe"),
                    r"C:\Program Files\Ollama\ollama.exe"],
        "Darwin": ["/usr/local/bin/ollama", "/opt/homebrew/bin/ollama",
                   "/Applications/Ollama.app/Contents/Resources/ollama"],
        "Linux": ["/usr/local/bin/ollama", "/usr/bin/ollama"],
    }.get(system, [])

    return next((path for path in candidates if exists(path)), None)


def install_command(machine: Machine, which=shutil.which) -> list[str] | None:
    """The command that installs Ollama on this OS, or None if it must be manual."""

    if machine.os == "Windows":
        return ["winget", "install", "-e", "--id", "Ollama.Ollama",
                "--accept-package-agreements", "--accept-source-agreements"] if which("winget") else None

    if machine.os == "Darwin":
        return ["brew", "install", "ollama"] if which("brew") else None

    return ["sh", "-c", f"curl -fsSL {INSTALL_SCRIPT} | sh"] if which("curl") else None


def start_server(binary: str, client: OllamaClient, wait: float = 30.0, popen=subprocess.Popen) -> bool:
    if client.running():
        return True

    kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL}

    if os.name == "nt":
        kwargs["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True

    popen([binary, "serve"], **kwargs)
    deadline = time.monotonic() + wait

    while time.monotonic() < deadline:
        if client.running():
            return True

        time.sleep(0.5)

    return False
