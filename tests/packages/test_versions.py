# tests/packages/test_versions.py

from jarvis.packages.versions import (
    parse_version,
    is_valid_version,
    compare_versions,
    is_newer_version,
    is_older_version,
    same_version,
    get_version_status,
)


def test_parse_version():

    version = parse_version("1.2.3")

    assert version is not None
    assert str(version) == "1.2.3"


def test_parse_invalid_version():

    assert parse_version("") is None
    assert parse_version("not-a-version") is None
    assert parse_version(None) is None


def test_valid_version():

    assert is_valid_version("1.0.0")
    assert is_valid_version("2.10.5")
    assert not is_valid_version("invalid")


def test_compare_older():

    assert (
        compare_versions(
            "1.0.0",
            "2.0.0",
        )
        == -1
    )


def test_compare_newer():

    assert (
        compare_versions(
            "2.0.0",
            "1.0.0",
        )
        == 1
    )


def test_compare_equal():

    assert (
        compare_versions(
            "1.0.0",
            "1.0.0",
        )
        == 0
    )


def test_invalid_comparison():

    assert (
        compare_versions(
            "invalid",
            "1.0.0",
        )
        is None
    )


def test_is_newer_version():

    assert is_newer_version(
        "1.0.0",
        "2.0.0",
    )

    assert not is_newer_version(
        "2.0.0",
        "1.0.0",
    )


def test_is_older_version():

    assert is_older_version(
        "2.0.0",
        "1.0.0",
    )

    assert not is_older_version(
        "1.0.0",
        "2.0.0",
    )


def test_same_version():

    assert same_version(
        "1.0.0",
        "1.0.0",
    )

    assert not same_version(
        "1.0.0",
        "2.0.0",
    )


def test_update_available():

    assert (
        get_version_status(
            "1.0.0",
            "2.0.0",
        )
        == "update-available"
    )


def test_up_to_date():

    assert (
        get_version_status(
            "1.0.0",
            "1.0.0",
        )
        == "up-to-date"
    )


def test_installed_newer():

    assert (
        get_version_status(
            "2.0.0",
            "1.0.0",
        )
        == "installed-newer"
    )


def test_invalid_status():

    assert (
        get_version_status(
            "invalid",
            "1.0.0",
        )
        == "invalid"
    )