# Configuration files for a user
import json
from pathlib import Path

# Default configuration
DEFAULT_CONFIG = {
    "history_limit": 1000,
    "prompt": "jarvis",
    "show_cwd": True,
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
    with config_file.open("r") as file:
        config.clear()
        config.update(json.load(file))
    # print("LOAD:",config)
    # check()
    get_config("history_limit")

# def check():
#     # print("After globacl config: ", config)    
# Saving config changes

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