"""Import any OpenAPI 3 document as a Provider: `riya connect openapi <url-or-file>`."""

from __future__ import annotations

import json
import re
from dataclasses import replace

from riya.connectors.spec import Auth, Operation, Paging, Param, Provider, SpecError

METHODS = ("get", "post", "put", "patch", "delete")
MAX_OPS = 400


def load_document(text: str) -> dict:
    try:
        return json.loads(text)

    except ValueError:
        try:
            import yaml

            data = yaml.safe_load(text)

        except ImportError as error:
            raise SpecError("This OpenAPI file is YAML; install PyYAML (pip install pyyaml) or give JSON.") from error

        except Exception as error:
            raise SpecError(f"Could not read the OpenAPI document: {error}") from error

        if not isinstance(data, dict):
            raise SpecError("That is not an OpenAPI document.")

        return data


def _ref(doc: dict, node, depth: int = 0):
    while isinstance(node, dict) and "$ref" in node and depth < 8:
        target = doc

        for part in node["$ref"].lstrip("#/").split("/"):
            target = target.get(part, {}) if isinstance(target, dict) else {}

        node, depth = target, depth + 1

    return node


def _schema_props(doc: dict, schema, depth: int = 0) -> tuple[dict, set]:
    schema = _ref(doc, schema) or {}
    props, required = {}, set(schema.get("required", []))

    for part in schema.get("allOf", []) if depth < 4 else []:
        sub_props, sub_req = _schema_props(doc, part, depth + 1)
        props.update(sub_props)
        required |= sub_req

    for key, value in (schema.get("properties") or {}).items():
        props[key] = _ref(doc, value) or {}

    return props, required


def _type(schema: dict) -> str:
    kind = (schema or {}).get("type", "string")

    return kind if kind in ("string", "integer", "number", "boolean", "array", "object") else "string"


def _op_name(method: str, path: str, operation: dict) -> str:
    raw = operation.get("operationId") or f"{method}_{path}"
    name = re.sub(r"[^a-z0-9]+", "_", re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", raw).lower()).strip("_")

    return name[:60] or f"{method}_op"


def _role(method: str, path: str) -> tuple[str, str]:
    segments = [s for s in path.strip("/").split("/") if s]
    ends_param = bool(segments) and segments[-1].startswith("{")
    resource = next((s for s in reversed(segments) if not s.startswith("{")), "root")
    resource = re.sub(r"[^a-z0-9]+", "_", resource.lower())
    role = {("get", False): "list", ("get", True): "get", ("post", False): "create", ("put", True): "update",
            ("patch", True): "update", ("delete", True): "delete"}.get((method, ends_param), "other")

    return role, resource


def to_provider(doc: dict, id: str, base_url: str | None = None, name: str | None = None,
                category: str = "openapi", origin: str | None = None) -> Provider:
    if not str(doc.get("openapi", "")).startswith("3") and "swagger" not in doc:
        raise SpecError("Not an OpenAPI 3 (or Swagger 2) document.")

    info = doc.get("info", {})
    base = base_url

    if base is None:
        servers = doc.get("servers") or []

        if servers:
            server = servers[0]
            base = re.sub(r"\{(\w+)\}", lambda m: str((server.get("variables", {}).get(m.group(1)) or {}).get("default", "")),
                          server.get("url", ""))
        elif doc.get("host"):
            base = f"{(doc.get('schemes') or ['https'])[0]}://{doc['host']}{doc.get('basePath', '')}"

    if base and base.startswith("/") and origin and origin.startswith(("http://", "https://")):
        from urllib.parse import urljoin

        base = urljoin(origin, base)

    if not base or not base.startswith(("http://", "https://")):
        raise SpecError("The document has no absolute server URL; pass one with --base.")

    ops, seen = [], set()
    paths = doc.get("paths", {})
    gets = {p for p, item in paths.items() if "get" in item}

    for path, item in paths.items():
        shared = item.get("parameters", [])

        for method in METHODS:
            operation = item.get(method)

            if not isinstance(operation, dict) or len(ops) >= MAX_OPS:
                continue

            params = []
            names = set()

            for raw in shared + operation.get("parameters", []):
                raw = _ref(doc, raw) or {}
                where = raw.get("in")

                if where not in ("path", "query") or raw.get("name") in names:
                    continue

                names.add(raw["name"])
                params.append(Param(raw["name"], where, _type(raw.get("schema", {})),
                                    bool(raw.get("required")) or where == "path", (raw.get("description") or "")[:120],
                                    tuple((raw.get("schema") or {}).get("enum", []) or ())))

            body = _ref(doc, operation.get("requestBody")) or {}
            content = (body.get("content") or {})
            form = False
            media = content.get("application/json") or content.get("application/x-www-form-urlencoded")

            if "application/json" not in content and "application/x-www-form-urlencoded" in content:
                form = True

            if media:
                props, required = _schema_props(doc, media.get("schema", {}))

                for key, value in props.items():
                    if key not in names:
                        params.append(Param(key, "body", _type(value), key in required, (value.get("description") or "")[:120]))

            for placeholder in re.findall(r"\{(\w+)\}", path):
                if placeholder not in names:
                    params.append(Param(placeholder, "path", "string", True))

            name_ = _op_name(method, path, operation)

            while name_ in seen:
                name_ += "_"

            seen.add(name_)
            role, resource = _role(method, path)
            kind = "read" if method == "get" else "destructive" if method == "delete" else "write"
            before = path if method in ("put", "patch", "delete") and path in gets else ""
            description = (operation.get("summary") or operation.get("description") or name_)[:140]
            ops.append(Operation(name_, method.upper(), path, kind, role, resource, tuple(params), "", Paging(),
                                 description, form=form, before=before))

    auth = Auth("none")

    for scheme in (doc.get("components", {}).get("securitySchemes") or doc.get("securityDefinitions") or {}).values():
        scheme = _ref(doc, scheme) or {}
        kind = scheme.get("type")

        if kind == "http" and scheme.get("scheme") == "bearer":
            auth = Auth("bearer")
        elif kind == "http" and scheme.get("scheme") == "basic":
            auth = Auth("basic")
        elif kind == "apiKey" and scheme.get("in") == "header":
            auth = Auth("header", scheme.get("name", "X-API-Key"), "")
        elif kind == "apiKey" and scheme.get("in") == "query":
            auth = Auth("query", param=scheme.get("name", "api_key"))
        elif kind in ("oauth2", "openIdConnect"):
            auth = Auth("oauth")
        else:
            continue

        break

    # Imported APIs often have public endpoints; send a key when one is stored,
    # but do not insist on one (the server says 401 if it is really needed).
    auth = replace(auth, optional=True)

    first_get = next((o for o in ops if o.method == "GET" and not o.path_params()), None)
    provider = Provider(id, name or info.get("title", id), category, base.rstrip("/"), auth, tuple(ops),
                        test=first_get.path if first_get else "")
    provider.validate()

    return provider
