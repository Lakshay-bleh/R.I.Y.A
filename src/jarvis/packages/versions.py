# src/jarvis/packages/versions.py

from packaging.version import InvalidVersion
from packaging.version import Version


def parse_version(version):
    if not isinstance(version, str):
        return None

    version = version.strip()

    if not version:
        return None

    try:
        return Version(version)
    except InvalidVersion:
        return None


def is_valid_version(version):
    return parse_version(version) is not None


def compare_versions(current, available):
    current_version = parse_version(current)
    available_version = parse_version(available)

    if current_version is None:
        return None

    if available_version is None:
        return None

    if current_version < available_version:
        return -1

    if current_version > available_version:
        return 1

    return 0


def is_newer_version(current, available):
    result = compare_versions(
        current,
        available,
    )

    return result == -1


def is_older_version(current, available):
    result = compare_versions(
        current,
        available,
    )

    return result == 1


def same_version(current, available):
    result = compare_versions(
        current,
        available,
    )

    return result == 0


def get_version_status(current, available):
    result = compare_versions(
        current,
        available,
    )

    if result is None:
        return "invalid"

    if result < 0:
        return "update-available"

    if result > 0:
        return "installed-newer"

    return "up-to-date"