from jarvis import __version__


def get_version(args=None):
    # Read the version baked into the package. The old implementation shelled
    # out to `git describe`, which always failed in a shipped binary because
    # there is no git repository (or git) next to the executable.
    print(f"JARVIS {__version__}")
