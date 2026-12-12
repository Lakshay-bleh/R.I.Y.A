"""Generates docs/Connectors.md from the live catalogues (so it cannot drift).

    python -m riya.connectors.docs > docs/Connectors.md
"""

from __future__ import annotations

from riya.connectors.catalog import builtin
from riya.mcpcat.catalog import CATALOG


def render() -> str:
    providers = sorted(builtin().values(), key=lambda p: (p.category, p.id))
    working = [p for p in providers if p.ops]
    ops = sum(len(p.ops) for p in providers)
    lines = [
        "# Connectors",
        "",
        "This file is generated (`python -m riya.connectors.docs`). Do not edit it by hand.",
        "",
        f"- **{len(CATALOG)} MCP servers** in the catalogue (`riya connect mcp catalog`)",
        f"- **{len(providers)} provider specs**, {len(working)} with tools, **{ops} operations** (`riya connect providers`)",
        "- Any OpenAPI 3 document becomes a provider with `riya connect openapi <url-or-file>`",
        "- Your own specs: JSON or YAML files in `~/.riya/providers/` (same shape as `riya.connectors.spec`)",
        "",
        "Every provider operation is a tool named `<connection>.<operation>`; reads run, writes ask first, are previewed "
        "(old -> new), recorded in `riya changes` and can be undone where the service allows. Specs come from each "
        "service's public API documentation. The ones marked *verified* were exercised against the live API; the rest are "
        "covered by mocked tests, so treat an unverified endpoint as likely-right rather than proven.",
        "",
        "## Provider specs",
        "",
    ]
    category = None

    for p in providers:
        if p.category != category:
            category = p.category
            lines += ["", f"### {category.title()}", "", "| Id | Name | Auth | Tools | Needs |", "| --- | --- | --- | --- | --- |"]

        needs = ", ".join(p.settings_needed()) or ""
        mark = " (verified)" if p.verified else ""
        note = " *" + p.note.split(".")[0] + "*" if p.note and not p.ops else ""
        lines.append(f"| `{p.id}` | {p.name}{mark}{note} | {p.auth.style} | {len(p.ops)} | {needs} |")

    lines += ["", "## MCP server catalogue", "", "| Id | Server | Runs via | Keys |", "| --- | --- | --- | --- |"]

    for e in sorted(CATALOG, key=lambda e: (e.category, e.id)):
        via = "remote (HTTP)" if e.transport == "http" else " / ".join(e.runners())
        keys = ", ".join(v.name for v in e.env if v.required) or ""
        lines.append(f"| `{e.id}` | {e.title} - {e.description} | {via} | {keys} |")

    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    print(render(), end="")
