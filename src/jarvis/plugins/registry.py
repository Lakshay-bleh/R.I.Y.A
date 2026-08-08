import json
from pathlib import Path


JARVIS_DIR = Path.home() / ".jarvis"
REGISTRY_FILE = JARVIS_DIR / "plugins.json"


def ensure_registry():
    JARVIS_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    if not REGISTRY_FILE.exists():
        REGISTRY_FILE.write_text(
            json.dumps(
                {"plugins": {}},
                indent=4,
            ),
            encoding="utf-8",
        )


def load_registry():
    ensure_registry()

    with open(
        REGISTRY_FILE,
        "r",
        encoding="utf-8",
    ) as file:
        return json.load(file)


def save_registry(data):
    ensure_registry()

    with open(
        REGISTRY_FILE,
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            data,
            file,
            indent=4,
        )


def is_enabled(name: str) -> bool:

    data = load_registry()

    # Plugins are enabled by default.
    return data["plugins"].get(
        name,
        {}
    ).get(
        "enabled",
        True,
    )


def set_enabled(name: str, enabled: bool):

    data = load_registry()

    if name not in data["plugins"]:
        data["plugins"][name] = {}

    data["plugins"][name]["enabled"] = enabled

    save_registry(data)