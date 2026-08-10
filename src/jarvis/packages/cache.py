import hashlib
import json
import shutil
from pathlib import Path


JARVIS_DIR = Path.home() / ".jarvis"
CACHE_DIR = JARVIS_DIR / "cache"
CACHE_INDEX_FILE = CACHE_DIR / "cache.json"


def _default_cache():
    return {
        "packages": {}
    }


def ensure_cache():
    CACHE_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    if not CACHE_INDEX_FILE.exists():
        CACHE_INDEX_FILE.write_text(
            json.dumps(
                _default_cache(),
                indent=4,
                sort_keys=True,
            ),
            encoding="utf-8",
        )


def load_cache():
    ensure_cache()

    try:
        data = json.loads(
            CACHE_INDEX_FILE.read_text(
                encoding="utf-8"
            )
        )
    except (
        json.JSONDecodeError,
        OSError,
    ):
        data = _default_cache()

    if not isinstance(data, dict):
        data = _default_cache()

    if not isinstance(
        data.get("packages"),
        dict,
    ):
        data["packages"] = {}

    return data


def save_cache(data):
    if not isinstance(data, dict):
        raise TypeError(
            "cache registry must be a dictionary."
        )

    if not isinstance(
        data.get("packages"),
        dict,
    ):
        data["packages"] = {}

    CACHE_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    CACHE_INDEX_FILE.write_text(
        json.dumps(
            data,
            indent=4,
            sort_keys=True,
        ),
        encoding="utf-8",
    )


def _cache_key(
    name,
    version,
):
    return f"{name}@{version}"


def cache_path(
    name,
    version,
):
    return (
        CACHE_DIR
        / name
        / version
    )


def cache_exists(
    name,
    version,
):
    data = load_cache()

    key = _cache_key(
        name,
        version,
    )

    entry = data["packages"].get(key)

    if entry is None:
        return False

    path = Path(
        entry.get(
            "path",
            "",
        )
    )

    return path.exists()


def get_cached_package(
    name,
    version,
):
    data = load_cache()

    key = _cache_key(
        name,
        version,
    )

    entry = data["packages"].get(key)

    if entry is None:
        return None

    path = Path(
        entry.get(
            "path",
            "",
        )
    )

    if not path.exists():
        return None

    return entry.copy()


def cache_package(
    name,
    version,
    source,
    metadata=None,
):
    source = Path(source).expanduser()

    if not source.exists():
        return (
            False,
            "Source package does not exist.",
        )

    destination = cache_path(
        name,
        version,
    )

    if destination.exists():
        if destination.is_dir():
            shutil.rmtree(destination)
        else:
            destination.unlink()

    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    if source.is_dir():
        shutil.copytree(
            source,
            destination,
        )
    else:
        destination.mkdir(
            parents=True,
            exist_ok=True,
        )

        shutil.copy2(
            source,
            destination / source.name,
        )

    data = load_cache()

    key = _cache_key(
        name,
        version,
    )

    data["packages"][key] = {
        "name": name,
        "version": version,
        "path": str(destination),
        "metadata": (
            metadata.copy()
            if isinstance(metadata, dict)
            else {}
        ),
    }

    save_cache(data)

    return (
        True,
        f"Package '{name}' "
        f"version '{version}' cached.",
    )


def remove_cached_package(
    name,
    version,
):
    data = load_cache()

    key = _cache_key(
        name,
        version,
    )

    entry = data["packages"].get(key)

    if entry is None:
        return (
            False,
            f"Package '{name}' "
            f"version '{version}' "
            "is not cached.",
        )

    path = Path(
        entry.get(
            "path",
            "",
        )
    )

    if path.exists():
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()

    del data["packages"][key]

    save_cache(data)

    return (
        True,
        f"Package '{name}' "
        f"version '{version}' "
        "removed from cache.",
    )


def clear_cache():
    data = load_cache()

    for entry in data["packages"].values():

        if not isinstance(
            entry,
            dict,
        ):
            continue

        path = Path(
            entry.get(
                "path",
                "",
            )
        )

        if path.exists():
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()

    data = _default_cache()

    save_cache(data)

    return (
        True,
        "Package cache cleared.",
    )


def list_cached_packages():
    data = load_cache()

    result = {}

    for key, entry in data["packages"].items():

        if not isinstance(
            entry,
            dict,
        ):
            continue

        path = Path(
            entry.get(
                "path",
                "",
            )
        )

        if path.exists():
            result[key] = entry.copy()

    return result


def cache_size():
    total = 0

    data = load_cache()

    for entry in data["packages"].values():

        if not isinstance(
            entry,
            dict,
        ):
            continue

        path = Path(
            entry.get(
                "path",
                "",
            )
        )

        if not path.exists():
            continue

        if path.is_file():
            total += path.stat().st_size
            continue

        for item in path.rglob("*"):
            if item.is_file():
                try:
                    total += item.stat().st_size
                except OSError:
                    pass

    return total


def package_checksum(path):
    path = Path(path).expanduser()

    if not path.exists():
        return None

    sha256 = hashlib.sha256()

    if path.is_file():
        with path.open("rb") as file:
            for chunk in iter(
                lambda: file.read(1024 * 1024),
                b"",
            ):
                sha256.update(chunk)

        return sha256.hexdigest()

    for item in sorted(
        path.rglob("*")
    ):
        if not item.is_file():
            continue

        relative = item.relative_to(path)

        sha256.update(
            str(relative).encode("utf-8")
        )

        with item.open("rb") as file:
            for chunk in iter(
                lambda: file.read(1024 * 1024),
                b"",
            ):
                sha256.update(chunk)

    return sha256.hexdigest()