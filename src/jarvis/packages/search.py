# src/jarvis/packages/search.py

from jarvis.packages.repositories import (
    search_packages,
)


def search(query):
    if not isinstance(query, str):
        return False, "Search query must be a string."

    query = query.strip()

    if not query:
        return False, "Search query cannot be empty."

    results = search_packages(query)

    return True, results


def format_results(results):
    if not results:
        return "No packages found."

    lines = []

    for package in results:
        name = package.get("name", "unknown")
        version = package.get("version", "unknown")
        description = package.get(
            "description",
            "",
        )
        repository = package.get(
            "repository",
            "unknown",
        )

        lines.append(
            f"{name} "
            f"{version} "
            f"[{repository}]"
        )

        if description:
            lines.append(
                f"  {description}"
            )

    return "\n".join(lines)