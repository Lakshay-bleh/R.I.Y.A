"""The built-in provider specs, plus any you add in ~/.riya/providers/."""

from __future__ import annotations

import json

from riya.connectors.spec import Provider, SpecError
from riya.connectors.spec_io import from_dict
from riya.paths import riya_home


def builtin() -> dict[str, Provider]:
    from riya.connectors.catalog import cloud, dev, misc, ops_data, payments_comms, work

    out: dict[str, Provider] = {}

    for module in (dev, cloud, payments_comms, work, ops_data, misc):
        for provider in module.PROVIDERS:
            if provider.id in out:
                raise SpecError(f"duplicate provider id {provider.id}")

            out[provider.id] = provider

    return out


def user_specs() -> dict[str, Provider]:
    """JSON/YAML specs dropped in ~/.riya/providers/ (or saved by `riya connect openapi`)."""

    folder = riya_home() / "providers"
    out: dict[str, Provider] = {}

    if not folder.is_dir():
        return out

    for path in sorted(folder.iterdir()):
        if path.suffix not in (".json", ".yaml", ".yml"):
            continue

        try:
            text = path.read_text(encoding="utf-8")

            if path.suffix == ".json":
                data = json.loads(text)
            else:
                import yaml

                data = yaml.safe_load(text)

            provider = from_dict(data)
            out[provider.id] = provider

        except Exception:
            continue  # a broken user file must not break the rest

    return out


def all_providers() -> dict[str, Provider]:
    merged = builtin()
    merged.update(user_specs())

    return merged


def get(provider_id: str) -> Provider | None:
    return all_providers().get(provider_id)


def search(text: str = "") -> list[Provider]:
    needle = text.lower().strip()
    items = sorted(all_providers().values(), key=lambda p: (p.category, p.id))

    if not needle:
        return items

    return [p for p in items if needle in f"{p.id} {p.name} {p.category} {p.note}".lower()]
