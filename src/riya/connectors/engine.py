"""Turns a Provider spec into RIYA tools: full CRUD, pagination, auth, rate
limits, and Approvals history with undo for every write."""

from __future__ import annotations

import base64
import json
import re
import threading
import time

from riya.connect.secrets import scrub
from riya.connectors.spec import PLACEHOLDER, Operation, Param, Provider
from riya.approvals import Approvals, approvals as default_approvals
from riya.tools.definition import Tool

MAX_BODY = 20000
MAX_PAGES = 5
JSON_TYPES = {"string", "integer", "number", "boolean", "array", "object"}


class ConnectorError(RuntimeError):
    pass


def dig(data, path: str):
    """a.b.0.c lookup; '' returns the data itself."""

    if not path:
        return data

    for part in path.split("."):
        if isinstance(data, list) and part.lstrip("-").isdigit():
            index = int(part)
            data = data[index] if -len(data) <= index < len(data) else None
        elif isinstance(data, dict):
            data = data.get(part)
        else:
            return None

    return data


def parse_link_next(header: str | None) -> str | None:
    for part in (header or "").split(","):
        match = re.match(r'\s*<([^>]+)>\s*;\s*rel="?next"?', part)

        if match:
            return match.group(1)

    return None


class Client:
    """One connection: base URL, credentials, session, rate limit."""

    def __init__(self, provider: Provider, settings: dict | None = None, secret: str | None = None,
                 session=None, clock=time.monotonic, sleep=time.sleep):
        self.provider = provider
        self.settings = dict(settings or {})
        self.secret = secret
        self._session = session
        self._clock, self._sleep = clock, sleep
        self._last = 0.0
        self._lock = threading.Lock()

    @property
    def session(self):
        if self._session is None:
            import requests

            self._session = requests.Session()

        return self._session

    def base(self) -> str:
        missing = [k for k in self.provider.settings_needed() if not self.settings.get(k)]

        if missing:
            raise ConnectorError(
                f"{self.provider.name} needs: {', '.join(missing)}. "
                f"Add with: riya connect add {self.provider.id} " + " ".join(f"--set {m}=..." for m in missing)
            )

        return PLACEHOLDER.sub(lambda m: str(self.settings[m.group(1)]), self.provider.base).rstrip("/")

    def _clean(self, text: str) -> str:
        if self.secret:
            text = text.replace(self.secret, "***")

        return scrub(text)

    def _throttle(self) -> None:
        if self.provider.rps <= 0:
            return

        with self._lock:
            wait = self._last + 1 / self.provider.rps - self._clock()

            if wait > 0:
                self._sleep(wait)

            self._last = self._clock()

    def _auth(self, headers: dict, params: dict) -> None:
        auth = self.provider.auth

        if auth.style == "none" or not self.secret:
            return

        if auth.style in ("bearer", "oauth"):
            headers[auth.header] = f"{auth.prefix}{self.secret}"

        elif auth.style == "header":
            headers[auth.header] = f"{auth.prefix}{self.secret}"

        elif auth.style == "basic":
            raw = self.secret if ":" in self.secret else f"{self.secret}:"
            headers[auth.header] = "Basic " + base64.b64encode(raw.encode()).decode()

        elif auth.style == "query":
            params[auth.param] = self.secret

    def request(self, method: str, path: str, query=None, body=None, form=False, url=None, raw_headers=None):
        """One HTTP call; returns (parsed, response)."""

        auth = self.provider.auth

        if auth.style != "none" and not self.secret and not auth.optional:
            raise ConnectorError(
                f"No key stored for {self.provider.name}. Run: riya connect add {self.provider.id} --token <key>"
            )

        headers = {"Accept": "application/json", **dict(self.provider.headers), **(raw_headers or {})}
        params = {k: v for k, v in (query or {}).items() if v is not None}
        self._auth(headers, params)
        self._throttle()
        target = url or (self.base() + "/" + path.lstrip("/"))
        kwargs = {"headers": headers, "params": params or None, "timeout": 30}

        if body is not None:
            if form:
                kwargs["data"] = body
            elif isinstance(body, (dict, list)):
                kwargs["json"] = body
            else:
                kwargs["data"] = str(body)

        try:
            response = self.session.request(method.upper(), target, **kwargs)

        except Exception as error:
            raise ConnectorError(self._clean(f"{type(error).__name__}: {error}")) from error

        text = response.text or ""

        if response.status_code >= 400:
            raise ConnectorError(f"{self.provider.name} replied {response.status_code}: {self._clean(text[:300])}")

        try:
            parsed = response.json() if text.strip() else None

        except ValueError:
            parsed = text[:MAX_BODY]

        return parsed, response


def _fill(path: str, args: dict) -> str:
    def sub(match):
        key = match.group(1)

        if args.get(key) in (None, ""):
            raise ConnectorError(f"Missing required value: {key}")

        from urllib.parse import quote

        return quote(str(args[key]), safe="")

    return PLACEHOLDER.sub(sub, path)


def _schema(op: Operation) -> dict:
    props = {}
    required = []

    for p in op.params:
        spec = {"type": p.type if p.type in JSON_TYPES else "string", "description": p.description or p.name}

        if p.enum:
            spec["enum"] = list(p.enum)

        props[p.name] = spec

        if p.required or p.where == "path":
            required.append(p.name)

    if op.role == "list" or (op.paging.kind != "none" and op.method.upper() == "GET"):
        props["limit"] = {"type": "integer", "description": "Max items to return"}
        props["pages"] = {"type": "integer", "description": f"Pages to fetch (default 1, max {MAX_PAGES})"}

    return {"type": "object", "properties": props, "required": required}


def _split(op: Operation, args: dict):
    path = _fill(op.path, args)
    query, body = {}, {}

    for p in op.params:
        if p.where == "path" or p.name not in args or args[p.name] is None:
            continue

        (query if p.where == "query" else body)[p.name] = args[p.name]

    return path, query, body


def build_tools(provider: Provider, client: Client, name: str | None = None, guard: Approvals | None = None) -> list[Tool]:
    """All tools of one connection. `name` is the connection name (tool prefix)."""

    name = name or provider.id
    guard = guard or default_approvals()
    tools: list[Tool] = []

    def run_op(op: Operation, args: dict):
        path, query, body = _split(op, args)

        if op.role == "list" or (op.paging.kind != "none" and op.method.upper() == "GET"):
            return list_op(op, args, path, query)

        parsed, _ = client.request(op.method, path, query, body or None, op.form)

        return dig(parsed, op.items) if op.items else parsed

    def list_op(op, args, path, query):
        paging = op.paging
        limit = int(args.get("limit") or paging.limit or 30)
        pages = max(1, min(int(args.get("pages") or 1), MAX_PAGES))
        out, url = [], None

        if paging.kind != "none" and paging.limit_param:
            query.setdefault(paging.limit_param, limit)

        for page in range(pages):
            if paging.kind == "page" and page:
                query[paging.param] = page + 1
            elif paging.kind == "offset" and page:
                query[paging.param] = page * limit

            parsed, response = client.request("GET", path, query, url=url)
            items = dig(parsed, op.items)
            out.extend(items if isinstance(items, list) else ([] if items is None else [items]))
            nxt = None

            if paging.kind == "link":
                nxt = parse_link_next(response.headers.get("Link"))
                url = nxt
                query = {} if nxt else query
            elif paging.kind == "cursor":
                cursor = dig(parsed, paging.next_path)
                nxt = cursor
                query[paging.param] = cursor
            elif paging.kind in ("page", "offset"):
                nxt = bool(items) and len(items) >= limit

            if not nxt:
                break

        return out[: limit * pages]

    def before_state(op: Operation, args: dict):
        """Current state of the thing about to change, when the API lets us read it."""

        reader = None

        if op.before:
            reader = op.before
        elif op.resource:
            get = provider.resource_ops(op.resource).get("get")
            reader = get.path if get else None

        if not reader:
            return None

        try:
            parsed, _ = client.request("GET", _fill(reader, args))

            return parsed

        except (ConnectorError, KeyError):
            return None

    def preview(op: Operation):
        def show(args: dict) -> str:
            _, _, body = _split(op, args)
            current = before_state(op, args) if op.kind != "read" else None
            lines = [f"{op.method} {op.path.format_map(_Safe(args))}"]

            for key, new in body.items():
                old = current.get(key) if isinstance(current, dict) else None

                lines.append(f"  {key}: {old!r} -> {new!r}" if isinstance(current, dict) else f"  {key}: {new!r}")

            if op.role == "delete" and isinstance(current, dict):
                lines.append("  deletes: " + json.dumps({k: current[k] for k in list(current)[:6]}, default=str)[:300])

            return "\n".join(lines)

        return show

    def undo_recipe(op: Operation, args: dict, before, result):
        siblings = provider.resource_ops(op.resource) if op.resource else {}

        def tool_of(role):
            return f"{name}.{siblings[role].name}"

        if op.role == "update" and isinstance(before, dict):
            _, _, body = _split(op, args)
            old = {k: before[k] for k in body if k in before}
            path_args = {k: args[k] for k in op.path_params()}

            return {"tool": f"{name}.{op.name}", "arguments": {**path_args, **old}} if old else None

        if op.role == "create" and "delete" in siblings:
            new_id = dig(result, op.id_field) if isinstance(result, (dict, list)) else None
            holders = siblings["delete"].path_params()

            if new_id is None or not holders:
                return None

            parent = {k: args[k] for k in holders[:-1] if k in args}

            return {"tool": tool_of("delete"), "arguments": {**parent, holders[-1]: new_id}}

        if op.role == "delete" and "create" in siblings and isinstance(before, dict):
            create = siblings["create"]
            fields = {p.name: before[p.name] for p in create.params if p.where == "body" and p.name in before}
            parent = {k: args[k] for k in create.path_params() if k in args}

            return {"tool": tool_of("create"), "arguments": {**parent, **fields}} if fields else None

        return None

    def handler_for(op: Operation):
        def handler(**args):
            if op.kind == "read":
                return run_op(op, args)

            before = before_state(op, args) if op.role in ("update", "delete") else None
            result = run_op(op, args)
            _, _, body = _split(op, args)
            target = ", ".join(f"{k}={args[k]}" for k in op.path_params() if k in args) or op.path
            guard.record_change(name, f"{name}.{op.name}", f"{op.role if op.role != 'other' else op.method} {op.resource or op.name}",
                                target, before, body or None, undo_recipe(op, args, before, result))

            return result

        return handler

    for op in provider.ops:
        read = op.kind == "read"
        tool = Tool(
            name=f"{name}.{op.name}",
            description=(op.description or f"{op.method} {op.path}") + f" ({provider.name})",
            handler=handler_for(op),
            input_schema=_schema(op),
            metadata={"version": "1.0.0", "author": f"connector:{provider.id}", "category": "connector",
                      "tags": ["connector", provider.id, provider.category],
                      "capabilities": ["network", "read"] if read else ["network", "write"] + (["delete"] if op.kind == "destructive" else []),
                      "input_description": ", ".join(p.name for p in op.params) or "No arguments.",
                      "output_description": f"Reply from {provider.name}.",
                      "risk": "safe" if read else "dangerous"},
        )

        if not read:
            tool.preview = preview(op)

        tools.append(tool)

    # Escape hatches for anything the spec does not list.
    def get_any(path: str, query=None):
        return client.request("GET", path, query)[0]

    def request_any(method: str, path: str, query=None, body=None):
        if method.upper() not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            raise ConnectorError("method must be GET, POST, PUT, PATCH or DELETE")

        parsed = client.request(method, path, query, body)[0]

        if method.upper() != "GET":
            guard.record_change(name, f"{name}.raw_request", method.upper(), path, None, body, None)

        return parsed

    path_prop = {"type": "string", "description": f"Path under the {provider.name} API"}
    tools.append(Tool(name=f"{name}.raw_get", description=f"GET any path of the {provider.name} API.", handler=get_any,
                      input_schema={"type": "object", "properties": {"path": path_prop, "query": {"type": "object"}},
                                    "required": ["path"]},
                      metadata={"version": "1.0.0", "author": f"connector:{provider.id}", "category": "connector",
                                "tags": ["connector", provider.id], "capabilities": ["network", "read"],
                                "input_description": "path, query", "output_description": "reply", "risk": "safe"}))
    tools.append(Tool(name=f"{name}.raw_request",
                      description=f"Any request to the {provider.name} API (writes are recorded and asked first).",
                      handler=request_any,
                      input_schema={"type": "object", "properties": {
                          "method": {"type": "string", "enum": ["GET", "POST", "PUT", "PATCH", "DELETE"]},
                          "path": path_prop, "query": {"type": "object"}, "body": {"type": "object"}},
                          "required": ["method", "path"]},
                      metadata={"version": "1.0.0", "author": f"connector:{provider.id}", "category": "connector",
                                "tags": ["connector", provider.id], "capabilities": ["network", "write"],
                                "input_description": "method, path, query, body", "output_description": "reply",
                                "risk": "dangerous"}))

    return tools


class _Safe(dict):
    def __init__(self, data):
        super().__init__(data)

    def __missing__(self, key):
        return "{" + key + "}"


def real_test(provider: Provider, client: Client) -> tuple[bool, str]:
    """`riya connect test`: one real, harmless read."""

    if not provider.test:
        return True, f"{provider.name}: no test endpoint defined (spec only)"

    if provider.auth.style != "none" and not client.secret and not provider.auth.optional:
        return False, f"No key stored for {provider.name}. Run: riya connect add {provider.id} --token <key>"

    try:
        parsed, response = client.request("GET", provider.test)

    except ConnectorError as error:
        return False, str(error)

    size = len(parsed) if isinstance(parsed, (list, dict)) else len(str(parsed))

    return True, f"{provider.name}: HTTP {response.status_code}, got {size} item(s) from {provider.test}"
