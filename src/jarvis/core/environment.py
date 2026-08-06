# Environment Variables

import json
from pathlib import Path


DEFAULT_ENVIRONMENT = {
    "HOME": str(Path.home()),
    "USER": "lakshay",
    "JARVIS_HOME": str(Path.home() / ".jarvis"),
}

environment = {}

home = Path.home()
jarvis_dir = home / ".jarvis"
environment_file = jarvis_dir / "environment.json"


def initialize_environment():
    """Create environment.json if it doesn't exist."""

    jarvis_dir.mkdir(parents=True, exist_ok=True)

    if not environment_file.exists():
        with environment_file.open("w") as file:
            json.dump(DEFAULT_ENVIRONMENT, file, indent=4)

    load_environment()


def load_environment():
    """Load environment.json into memory."""

    with environment_file.open("r") as file:
        environment.clear()
        environment.update(json.load(file))

    updated = False

    # Add any new default variables
    for key, value in DEFAULT_ENVIRONMENT.items():
        if key not in environment:
            environment[key] = value
            updated = True

    if updated:
        save_environment()


def save_environment():
    """Save environment variables to disk."""

    with environment_file.open("w") as file:
        json.dump(environment, file, indent=4)


def get_env(key):
    """Return an environment variable."""

    return environment.get(key)


def set_env(key, value):
    """Create or update an environment variable."""

    environment[key] = value
    save_environment()

    return True


def unset_env(key):
    """Remove a single environment variable."""

    if key not in environment:
        return False

    del environment[key]
    save_environment()

    return True


def reset_environment():
    """Restore the default environment."""

    environment.clear()
    environment.update(DEFAULT_ENVIRONMENT)
    save_environment()


def get_all_env():
    """Return all environment variables."""

    return environment