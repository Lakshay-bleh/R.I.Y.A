# Configuration files for a user
import json
from pathlib import Path

# Default configuration
DEFAULT_CONFIG = {
    "prompt": "JARVIS",
    "history_limit": 1000,
    "show_cwd": True,
    "startup_banner": True,
    "prompt_symbol": ">",
    "show_timestamp": False
}

# Storage
home = Path.home()
jarvis_dir = home / ".jarvis"
config_file = jarvis_dir / "config.json"

config = {}

# Create config.json if it does not exist

def initialize_config():
    # print("Initializing config")
    """Create config.json if it doesn't exist."""
    global DEFAULT_CONFIG
    # print(DEFAULT_CONFIG)
    jarvis_dir.mkdir(parents=True, exist_ok=True)
    # print("BEFORE: ", config)
    if not config_file.exists():
        with config_file.open("w") as file:
            json.dump(DEFAULT_CONFIG, file, indent=4)
    load_config()


# Load config into memory
def load_config():
    """Load config.json into memory and add missing default keys."""

    with config_file.open("r") as file:
        config.clear()
        config.update(json.load(file))

    updated = False

    # Add any new keys introduced in DEFAULT_CONFIG
    for key, value in DEFAULT_CONFIG.items():
        if key not in config:
            config[key] = value
            updated = True

    # Save only if we added new keys
    if updated:
        save_config()


def save_config():
    """Write current configuration to disk."""
    with config_file.open("w") as file:
        json.dump(config, file, indent=4)


# Returning configurtion values
def get_config(key):
    """Return a configuration value."""
    # print(config)
    # print(config)
    return config.get(key)

def set_config(key, value):
    if key not in config:
        return False

    config[key] = value
    save_config()
    return True

def get_all_config():
    """Return the complete configuration."""
    return config

def reset_config():
    """Restore the entire configuration to defaults."""

    config.clear()
    config.update(DEFAULT_CONFIG)
    save_config()


def reset_key(key):
    """Restore a single configuration key."""

    if key not in DEFAULT_CONFIG:
        return False

    config[key] = DEFAULT_CONFIG[key]
    save_config()
    return True