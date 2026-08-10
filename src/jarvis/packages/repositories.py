# src/jarvis/packages/repositories.py

import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


JARVIS_DIR = Path.home() / ".jarvis"
REPOSITORY_FILE = JARVIS_DIR / "repositories.json"


def _default_registry():
    return {
        "repositories": {}
    }


def ensure_repository_registry():
    JARVIS_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    if not REPOSITORY_FILE.exists():
        REPOSITORY_FILE.write_text(
            json.dumps(
                _default_registry(),
                indent=4,
                sort_keys=True,
            ),
            encoding="utf-8",
        )


def load_repositories():
    ensure_repository_registry()

    try:
        data = json.loads(
            REPOSITORY_FILE.read_text(
                encoding="utf-8"
            )
        )
    except (
        json.JSONDecodeError,
        OSError,
    ):
        data = _default_registry()

    if not isinstance(data, dict):
        data = _default_registry()

    if not isinstance(
        data.get("repositories"),
        dict,
    ):
        data["repositories"] = {}

    return data


def save_repositories(data):
    if not isinstance(data, dict):
        raise TypeError(
            "repository registry must be a dictionary."
        )

    if not isinstance(
        data.get("repositories"),
        dict,
    ):
        data["repositories"] = {}

    JARVIS_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    REPOSITORY_FILE.write_text(
        json.dumps(
            data,
            indent=4,
            sort_keys=True,
        ),
        encoding="utf-8",
    )


def validate_repository_url(url):
    if not isinstance(url, str):
        return False

    url = url.strip()

    if not url:
        return False

    return (
        url.startswith("http://")
        or url.startswith("https://")
        or url.startswith("file://")
    )


def add_repository(
    name,
    url,
    enabled=True,
):
    if not isinstance(name, str) or not name.strip():
        return False, "Repository name cannot be empty."

    name = name.strip()

    if not validate_repository_url(url):
        return False, "Invalid repository URL."

    data = load_repositories()

    if name in data["repositories"]:
        return (
            False,
            f"Repository '{name}' already exists.",
        )

    data["repositories"][name] = {
        "url": url.strip(),
        "enabled": bool(enabled),
    }

    save_repositories(data)

    return (
        True,
        f"Repository '{name}' added.",
    )


def remove_repository(name):
    data = load_repositories()

    if name not in data["repositories"]:
        return (
            False,
            f"Repository '{name}' does not exist.",
        )

    del data["repositories"][name]

    save_repositories(data)

    return (
        True,
        f"Repository '{name}' removed.",
    )


def repository_exists(name):
    data = load_repositories()

    return name in data["repositories"]


def get_repository(name):
    data = load_repositories()

    return data["repositories"].get(name)


def list_repositories():
    data = load_repositories()

    return data["repositories"].copy()


def set_repository_enabled(name, enabled):
    data = load_repositories()

    repository = data["repositories"].get(name)

    if repository is None:
        return (
            False,
            f"Repository '{name}' does not exist.",
        )

    repository["enabled"] = bool(enabled)

    save_repositories(data)

    return (
        True,
        f"Repository '{name}' "
        f"{'enabled' if enabled else 'disabled'}.",
    )


def enable_repository(name):
    return set_repository_enabled(
        name,
        True,
    )


def disable_repository(name):
    return set_repository_enabled(
        name,
        False,
    )


def get_enabled_repositories():
    data = load_repositories()

    return {
        name: repository
        for name, repository
        in data["repositories"].items()
        if repository.get("enabled", False)
    }


def _load_local_repository(path):
    path = Path(path).expanduser()

    if not path.exists():
        return False, "Repository path does not exist."

    if not path.is_file():
        return False, "Repository path is not a file."

    try:
        data = json.loads(
            path.read_text(
                encoding="utf-8"
            )
        )
    except json.JSONDecodeError:
        return False, "Repository contains invalid JSON."
    except OSError as error:
        return False, f"Could not read repository: {error}"

    if not isinstance(data, dict):
        return False, "Repository must contain an object."

    packages = data.get("packages", [])

    if not isinstance(packages, list):
        return False, "Repository packages must be a list."

    return True, packages


def _load_remote_repository(url):
    request = Request(
        url,
        headers={
            "User-Agent": "JARVIS-Package-Manager"
        },
    )

    try:
        with urlopen(
            request,
            timeout=15,
        ) as response:

            content = response.read().decode(
                "utf-8"
            )

    except HTTPError as error:
        return (
            False,
            f"Repository returned HTTP {error.code}.",
        )

    except URLError as error:
        return (
            False,
            f"Could not reach repository: {error.reason}",
        )

    except OSError as error:
        return (
            False,
            f"Could not read repository: {error}",
        )

    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        return (
            False,
            "Repository contains invalid JSON.",
        )

    if not isinstance(data, dict):
        return (
            False,
            "Repository must contain an object.",
        )

    packages = data.get("packages", [])

    if not isinstance(packages, list):
        return (
            False,
            "Repository packages must be a list.",
        )

    return True, packages


def load_repository(name):
    repository = get_repository(name)

    if repository is None:
        return (
            False,
            f"Repository '{name}' does not exist.",
        )

    url = repository.get("url")

    if not validate_repository_url(url):
        return (
            False,
            f"Repository '{name}' has an invalid URL.",
        )

    if url.startswith("file://"):
        path = url[7:]
        return _load_local_repository(path)

    if url.startswith("http://") or url.startswith(
        "https://"
    ):
        return _load_remote_repository(url)

    return (
        False,
        f"Unsupported repository URL: {url}",
    )


def search_repository(
    repository_name,
    query,
):
    success, result = load_repository(
        repository_name
    )

    if not success:
        return False, result

    query = str(query).lower()

    matches = []

    for package in result:

        if not isinstance(package, dict):
            continue

        name = str(
            package.get("name", "")
        ).lower()

        description = str(
            package.get("description", "")
        ).lower()

        if (
            query in name
            or query in description
        ):
            matches.append(package)

    return True, matches


def find_package(
    name,
    repository_name=None,
):
    if repository_name is not None:
        success, packages = load_repository(
            repository_name
        )

        if not success:
            return False, packages

        for package in packages:

            if not isinstance(package, dict):
                continue

            if package.get("name") == name:
                return True, package

        return (
            False,
            f"Package '{name}' was not found "
            f"in repository '{repository_name}'.",
        )

    repositories = get_enabled_repositories()

    for repository in repositories:

        repository_name = repository

        success, packages = load_repository(
            repository_name
        )

        if not success:
            continue

        for package in packages:

            if not isinstance(package, dict):
                continue

            if package.get("name") == name:
                return True, package

    return (
        False,
        f"Package '{name}' was not found "
        "in enabled repositories.",
    )


def search_packages(query):
    results = []

    repositories = get_enabled_repositories()

    for repository_name in repositories:

        success, packages = search_repository(
            repository_name,
            query,
        )

        if not success:
            continue

        for package in packages:

            item = dict(package)

            item.setdefault(
                "repository",
                repository_name,
            )

            results.append(item)

    return results