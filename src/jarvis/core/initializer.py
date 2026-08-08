# Intialize JARVIS before starting
from jarvis.core.config import initialize_config
from jarvis.core.environment import initialize_environment
from jarvis.core.history_store import initialize_storage
from jarvis.plugins.loader import PluginLoader
from jarvis.core.notes_store import initialize_notes
# from jarvis.core.autocomplete import initialize_autocomplete

plugin_loader = None

def initialize():
    """
    Initialize all JARVIS core services.
    """

    global plugin_loader

    initialize_config()
    initialize_storage()
    initialize_environment()
    initialize_notes()

    plugin_loader = PluginLoader()

    plugin_loader.discover_and_load(
        "jarvis.plugins.examples"
    )