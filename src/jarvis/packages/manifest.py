import json
from pathlib import Path

from jarvis.packages.api import Package


PACKAGE_DIR = Path.home() / ".jarvis" / "packages"


def manifest_path(name: str) -> Path:
    return PACKAGE_DIR / name / "package.json"


def create_manifest(package: Package):
    path = manifest_path(package.name)

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    data = {
        "name": package.name,
        "version": package.version,
        "description": package.description,
        "dependencies": package.dependencies,
        "metadata": package.metadata,
    }

    path.write_text(
        json.dumps(
            data,
            indent=4,
            sort_keys=True,
        ),
        encoding="utf-8",
    )

    return path


def load_manifest(name: str):
    path = manifest_path(name)

    if not path.exists():
        return None

    try:
        data = json.loads(
            path.read_text(
                encoding="utf-8"
            )
        )
    except (
        json.JSONDecodeError,
        OSError,
    ):
        return None

    if not isinstance(data, dict):
        return None

    return data


def delete_manifest(name: str):
    path = manifest_path(name)

    if not path.exists():
        return False

    path.unlink()

    return True