from jarvis.packages.registry import (
    list_packages,
)


def freeze_packages():
    packages = list_packages()

    result = []

    for name in sorted(packages):

        package = packages[name]

        if not isinstance(package, dict):
            continue

        version = package.get(
            "version",
            "",
        )

        result.append(
            f"{name}=={version}"
        )

    return result


def freeze_text():
    return "\n".join(
        freeze_packages()
    )


def save_freeze(path):
    from pathlib import Path

    path = Path(path).expanduser()

    path.write_text(
        freeze_text(),
        encoding="utf-8",
    )

    return (
        True,
        f"Package freeze written to {path}.",
    )