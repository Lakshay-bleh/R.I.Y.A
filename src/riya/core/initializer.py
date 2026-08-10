# Initialize RIYA before starting
from riya.core.config import initialize_config
from riya.core.environment import initialize_environment
from riya.core.history_store import initialize_storage
from riya.plugins.loader import PluginLoader
from riya.core.notes_store import initialize_notes
# from riya.core.autocomplete import initialize_autocomplete

plugin_loader = None

def initialize():
    """
    Initialize all RIYA core services.
    """

    global plugin_loader

    initialize_config()
    initialize_storage()
    initialize_environment()
    initialize_notes()

    plugin_loader = PluginLoader()

    plugin_loader.discover_and_load(
        "riya.plugins.examples"
    )