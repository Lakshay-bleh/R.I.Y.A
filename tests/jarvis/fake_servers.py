"""Stand-in local model servers, speaking Ollama's and OpenAI's HTTP APIs.

Written from the documented APIs; the real Ollama/LM Studio were not
available when these were made, so they pin the request/response shapes
RIYA relies on.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer


class _Server:
    def __init__(self):
        self.requests: list[dict] = []
        self.replies: list = []  # popped for chat calls; (status, body) or body
        handler = self._make_handler()
        self.http = HTTPServer(("127.0.0.1", 0), handler)
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def close(self):
        self.http.shutdown()

    def _make_handler(self):
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def _send(self, status, body, raw=False):
                data = body if raw else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _body(self):
                length = int(self.headers.get("Content-Length") or 0)

                return json.loads(self.rfile.read(length)) if length else {}

            def do_GET(self):
                owner.requests.append({"method": "GET", "path": self.path})
                status, body = owner.get(self.path)
                self._send(status, body)

            def do_POST(self):
                body = self._body()
                owner.requests.append({"method": "POST", "path": self.path, "body": body})
                result = owner.post(self.path, body, self)

                if result is not None:
                    self._send(*result)

            def log_message(self, *args):
                pass

        return Handler

    def get(self, path):
        return 404, {}

    def post(self, path, body, handler):
        return 404, {}

    def chat_requests(self):
        return [r["body"] for r in self.requests if r["method"] == "POST" and r["path"].endswith("chat") or r["path"].endswith("completions")]


class FakeOllama(_Server):
    def __init__(self, models=None):
        self.models = models if models is not None else []
        self.show = {}
        self.embedding = [0.1, 0.2, 0.3]
        super().__init__()

    def get(self, path):
        if path == "/api/tags":
            return 200, {"models": [
                {"name": m["name"], "size": m.get("size", 0),
                 "details": {"parameter_size": m.get("params", ""), "quantization_level": m.get("quant", "")}}
                for m in self.models
            ]}

        return 404, {}

    def post(self, path, body, handler):
        if path == "/api/show":
            if body["model"] in self.show:
                return 200, self.show[body["model"]]

            return 404, {"error": "not found"}

        if path == "/api/chat":
            reply = self.replies.pop(0)

            return reply if isinstance(reply, tuple) else (200, reply)

        if path == "/api/embed":
            return 200, {"embeddings": [self.embedding for _ in body["input"]]}

        if path == "/api/pull":
            lines = [
                {"status": "pulling manifest"},
                {"status": "downloading", "total": 100, "completed": 50},
                {"status": "downloading", "total": 100, "completed": 100},
                {"status": "success"},
            ]
            payload = ("\n".join(json.dumps(x) for x in lines) + "\n").encode()
            handler._send(200, payload, raw=True)

            return None

        return 404, {}


def ollama_message(content="", tool_calls=None, thinking=""):
    message = {"role": "assistant", "content": content}

    if tool_calls:
        message["tool_calls"] = [{"function": {"name": n, "arguments": a}} for n, a in tool_calls]

    if thinking:
        message["thinking"] = thinking

    return {"model": "m", "message": message, "done": True}


class FakeOpenAI(_Server):
    def __init__(self, models=("local-model",), lmstudio=False):
        self.models = list(models)
        self.lmstudio = lmstudio
        super().__init__()

    def get(self, path):
        if path == "/v1/models":
            return 200, {"object": "list", "data": [{"id": m, "object": "model"} for m in self.models]}

        if path == "/api/v0/models" and self.lmstudio:
            return 200, {"data": [
                {"id": "qwen2.5-vl-7b-instruct", "type": "vlm", "quantization": "Q4_K_M", "max_context_length": 32768},
                {"id": "text-embedding-nomic-embed-text-v1.5", "type": "embeddings"},
                {"id": "qwen3-8b", "type": "llm", "quantization": "Q4_K_M", "max_context_length": 40960},
            ]}

        return 404, {}

    def post(self, path, body, handler):
        if path == "/v1/chat/completions":
            reply = self.replies.pop(0)

            return reply if isinstance(reply, tuple) else (200, reply)

        if path == "/v1/embeddings":
            return 200, {"data": [{"embedding": [1.0, 0.0]} for _ in body["input"]]}

        return 404, {}


def openai_message(content="", tool_calls=None):
    message = {"role": "assistant", "content": content}

    if tool_calls:
        message["tool_calls"] = [
            {"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
            for i, (n, a) in enumerate(tool_calls)
        ]

    return {"choices": [{"index": 0, "message": message, "finish_reason": "stop"}]}
