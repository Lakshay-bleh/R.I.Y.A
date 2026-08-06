# Store Local Session Variables

variables = {}


def get_var(key):
    """Return a session variable."""
    return variables.get(key)


def set_var(key, value):
    """Create or update a session variable."""
    variables[key] = value
    return True


def unset_var(key):
    """Remove a session variable."""

    if key not in variables:
        return False

    del variables[key]
    return True


def reset_vars():
    """Remove all session variables."""
    variables.clear()


def get_all_vars():
    """Return all session variables."""
    return variables