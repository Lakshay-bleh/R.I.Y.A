"""Provider <-> plain dict (JSON/YAML files in ~/.riya/providers/)."""

from __future__ import annotations

from dataclasses import asdict

from riya.connectors.spec import Auth, Operation, Paging, Param, Provider, SpecError


def to_dict(provider: Provider) -> dict:
    data = asdict(provider)
    data["headers"] = dict(provider.headers)

    return data


def _op(raw: dict) -> Operation:
    paging = Paging(**raw.get("paging", {}))
    params = tuple(Param(**{**p, "enum": tuple(p.get("enum", ()))}) for p in raw.get("params", ()))

    return Operation(**{**raw, "paging": paging, "params": params})


def from_dict(data: dict) -> Provider:
    if not isinstance(data, dict) or "id" not in data or "base" not in data:
        raise SpecError("A provider spec needs at least id and base.")

    ops = tuple(_op(o) for o in data.get("ops", ()))
    headers = data.get("headers", {})
    provider = Provider(
        id=data["id"], name=data.get("name", data["id"]), category=data.get("category", "custom"), base=data["base"],
        auth=Auth(**data.get("auth", {})), ops=ops,
        headers=tuple(headers.items()) if isinstance(headers, dict) else tuple(map(tuple, headers)),
        test=data.get("test", ""), rps=float(data.get("rps", 0)), note=data.get("note", ""),
        verified=bool(data.get("verified", False)),
    )
    provider.validate()

    return provider
