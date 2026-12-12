"""A compact way to write provider specs.

    P("github", "GitHub", "source", "https://api.github.com", bearer(), test="/user", res=[
        R("repos", "/user/repos", fields="name* description private:bool", update="PATCH",
          item="/repos/{owner}/{repo}"),
    ])

R() expands one resource into list/get/create/update/delete operations.
Field syntax: `name`, `name:type`, `name*` (required) or `name:type*`.
"""

from __future__ import annotations

from riya.connectors.spec import PLACEHOLDER, Auth, Operation, Paging, Param, Provider

TYPES = {"int": "integer", "bool": "boolean", "num": "number", "list": "array", "obj": "object", "str": "string"}


def bearer(prefix: str = "Bearer ", header: str = "Authorization", help: str = "", optional: bool = False) -> Auth:
    return Auth("bearer", header, prefix, help=help, optional=optional)


def header(name: str, prefix: str = "", help: str = "", optional: bool = False) -> Auth:
    return Auth("header", name, prefix, help=help, optional=optional)


def basic(help: str = "") -> Auth:
    return Auth("basic", "Authorization", "", help=help)


def query(param: str, help: str = "") -> Auth:
    return Auth("query", param=param, help=help)


def noauth() -> Auth:
    return Auth("none")


def page(param: str = "page", limit: str = "per_page", n: int = 30) -> Paging:
    return Paging("page", param, limit, n)


def offset(param: str = "offset", limit: str = "limit", n: int = 30) -> Paging:
    return Paging("offset", param, limit, n)


def cursor(param: str, next_path: str, limit: str = "limit", n: int = 30) -> Paging:
    return Paging("cursor", param, limit, n, next_path)


def link(limit: str = "per_page", n: int = 30) -> Paging:
    return Paging("link", "", limit, n)


def _fields(spec: str, where: str = "body") -> list[Param]:
    out = []

    for token in spec.split():
        # `name*` or `name:type*` or `name*:type` all mean "required".
        required = "*" in token
        token = token.replace("*", "")
        name, _, kind = token.partition(":")
        out.append(Param(name, where, TYPES.get(kind, kind or "string"), required))

    return out


def _path_params(path: str) -> list[Param]:
    return [Param(name, "path", "string", True) for name in PLACEHOLDER.findall(path)]


def R(name: str, path: str, *, item: str | None = None, items: str = "", fields: str = "", filters: str = "",
      paging: Paging | None = None, ops: str = "lgcud", update: str = "PATCH", id_field: str = "id",
      create_path: str | None = None, desc: str = "") -> list[Operation]:
    """One resource: list (l), get (g), create (c), update (u), delete (d)."""

    item = item if item is not None else path.rstrip("/") + "/{id}"
    label = desc or name.replace("_", " ")
    out: list[Operation] = []
    paging = paging or Paging()

    if "l" in ops:
        out.append(Operation(f"{name}_list", "GET", path, "read", "list", name,
                             tuple(_path_params(path)) + tuple(_fields(filters, "query")), items, paging,
                             f"List {label}", id_field=id_field))

    if "g" in ops:
        out.append(Operation(f"{name}_get", "GET", item, "read", "get", name, tuple(_path_params(item)), "", Paging(),
                             f"Get one of {label}"))

    if "c" in ops:
        cpath = create_path or path
        out.append(Operation(f"{name}_create", "POST", cpath, "write", "create", name,
                             tuple(_path_params(cpath)) + tuple(_fields(fields)), "", Paging(), f"Create in {label}",
                             id_field=id_field))

    if "u" in ops:
        out.append(Operation(f"{name}_update", update, item, "write", "update", name,
                             tuple(_path_params(item)) + tuple(_fields(fields)), "", Paging(), f"Update one of {label}"))

    if "d" in ops:
        out.append(Operation(f"{name}_delete", "DELETE", item, "destructive", "delete", name, tuple(_path_params(item)),
                             "", Paging(), f"Delete one of {label}"))

    return out


def A(name: str, method: str, path: str, *, fields: str = "", filters: str = "", kind: str | None = None,
      items: str = "", desc: str = "", paging: Paging | None = None, form: bool = False) -> list[Operation]:
    """A single operation that is not plain CRUD (send a message, trigger a build...)."""

    method = method.upper()
    kind = kind or ("read" if method == "GET" else "write")
    params = tuple(_path_params(path)) + tuple(_fields(filters, "query")) + tuple(_fields(fields))

    return [Operation(name, method, path, kind, "other", "", params, items, paging or Paging(), desc or name, form=form)]


def P(id: str, name: str, category: str, base: str, auth: Auth, *, res=(), test: str = "", headers: dict | None = None,
      rps: float = 0.0, note: str = "", verified: bool = False) -> Provider:
    ops: list[Operation] = []

    for group in res:
        ops.extend(group)

    provider = Provider(id, name, category, base, auth, tuple(ops), tuple((headers or {}).items()), test, rps, note,
                        verified)
    provider.validate()

    return provider
