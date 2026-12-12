"""The provider spec format.

A provider is plain data: where its API lives, how it authenticates, and what
it holds (resources with list/get/create/update/delete endpoints, or single
operations). One generic engine turns every spec into RIYA tools, so adding a
service means adding a spec, not code. Specs can be written in Python
(riya.connectors.dsl), as JSON/YAML files in ~/.riya/providers/, or imported
from any OpenAPI 3 document.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

KINDS = ("read", "write", "destructive")
AUTH_STYLES = ("bearer", "basic", "header", "query", "none", "oauth")
PAGING_KINDS = ("none", "page", "offset", "cursor", "link")
PARAM_WHERE = ("path", "query", "body")
ROLES = ("list", "get", "create", "update", "delete", "other")
NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
PLACEHOLDER = re.compile(r"\{(\w+)\}")


class SpecError(ValueError):
    pass


@dataclass(frozen=True)
class Auth:
    style: str = "bearer"
    header: str = "Authorization"  # bearer/header/basic: header name
    prefix: str = "Bearer "  # bearer/header: text before the key
    param: str = ""  # query: parameter name
    help: str = ""  # where the user finds the key
    optional: bool = False  # public reads work without a key (GitHub, Hacker News...)

    def validate(self) -> None:
        if self.style not in AUTH_STYLES:
            raise SpecError(f"auth style must be one of {AUTH_STYLES}")

        if self.style == "query" and not self.param:
            raise SpecError("query auth needs a param name")


@dataclass(frozen=True)
class Paging:
    kind: str = "none"
    param: str = "page"  # page number / offset / cursor request parameter
    limit_param: str = "limit"
    limit: int = 30
    next_path: str = ""  # cursor: where the response holds the next cursor

    def validate(self) -> None:
        if self.kind not in PAGING_KINDS:
            raise SpecError(f"paging kind must be one of {PAGING_KINDS}")


@dataclass(frozen=True)
class Param:
    name: str
    where: str = "query"
    type: str = "string"
    required: bool = False
    description: str = ""
    enum: tuple = ()

    def validate(self) -> None:
        if self.where not in PARAM_WHERE:
            raise SpecError(f"param '{self.name}': where must be one of {PARAM_WHERE}")


@dataclass(frozen=True)
class Operation:
    name: str  # tool suffix, e.g. repos_list
    method: str
    path: str
    kind: str = "read"
    role: str = "other"
    resource: str = ""
    params: tuple = ()
    items: str = ""  # where the list lives in the response ("" = the response)
    paging: Paging = field(default_factory=Paging)
    description: str = ""
    form: bool = False  # form-encoded body
    id_field: str = "id"  # in a create response: the new object's id
    before: str = ""  # GET path used to read the current state before a write

    def path_params(self) -> list[str]:
        return PLACEHOLDER.findall(self.path)

    def validate(self) -> None:
        if self.kind not in KINDS:
            raise SpecError(f"{self.name}: kind must be one of {KINDS}")

        if self.role not in ROLES:
            raise SpecError(f"{self.name}: role must be one of {ROLES}")

        if self.method.upper() not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            raise SpecError(f"{self.name}: bad method {self.method}")

        if self.kind == "read" and self.method.upper() != "GET" and not self.name.endswith(("_search", "_query")):
            # a POST used to read (search/query) is allowed only when named so
            raise SpecError(f"{self.name}: a {self.method} operation must be classed write or destructive")

        if self.kind != "read" and self.method.upper() == "GET":
            raise SpecError(f"{self.name}: a GET cannot be a {self.kind}")

        self.paging.validate()
        declared = {p.name for p in self.params if p.where == "path"}

        for placeholder in self.path_params():
            if placeholder not in declared:
                raise SpecError(f"{self.name}: path placeholder {{{placeholder}}} has no path param")

        for param in self.params:
            param.validate()


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    category: str
    base: str  # may contain {setting} placeholders, e.g. https://{subdomain}.zendesk.com
    auth: Auth = field(default_factory=Auth)
    ops: tuple = ()
    headers: tuple = ()  # ((name, value), ...)
    test: str = ""  # a harmless GET used by `riya connect test`
    rps: float = 0.0  # polite rate limit: max requests per second (0 = none)
    note: str = ""
    verified: bool = False  # exercised against the real API

    def settings_needed(self) -> list[str]:
        return sorted(set(PLACEHOLDER.findall(self.base)))

    def validate(self) -> None:
        if not NAME.match(self.id):
            raise SpecError(f"bad provider id '{self.id}'")

        if not self.base.startswith(("http://", "https://", "{")):
            raise SpecError(f"{self.id}: base must be a URL")

        self.auth.validate()
        names = set()

        for op in self.ops:
            op.validate()

            if op.name in names:
                raise SpecError(f"{self.id}: duplicate operation {op.name}")

            names.add(op.name)

    def op(self, name: str) -> Operation | None:
        return next((o for o in self.ops if o.name == name), None)

    def resource_ops(self, resource: str) -> dict:
        return {o.role: o for o in self.ops if o.resource == resource and o.role != "other"}
