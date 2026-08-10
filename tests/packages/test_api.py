# tests/packages/test_api.py

from jarvis.packages.api import (
    Package,
    validate_package,
)


def test_valid_package():

    package = Package(
        name="test-package",
        version="1.0.0",
        description="Test package.",
        dependencies=["requests"],
        metadata={
            "author": "JARVIS",
        },
    )

    assert validate_package(package) == []


def test_invalid_package_type():

    errors = validate_package("test")

    assert errors == [
        "package must be a Package instance."
    ]


def test_empty_name():

    package = Package(
        name="",
        version="1.0.0",
    )

    errors = validate_package(package)

    assert "Package name must be a non-empty string." in errors


def test_empty_version():

    package = Package(
        name="test",
        version="",
    )

    errors = validate_package(package)

    assert (
        "Package version must be a non-empty string."
        in errors
    )


def test_invalid_description():

    package = Package(
        name="test",
        version="1.0.0",
        description=123,
    )

    errors = validate_package(package)

    assert (
        "Package description must be a string."
        in errors
    )


def test_invalid_dependencies():

    package = Package(
        name="test",
        version="1.0.0",
        dependencies="requests",
    )

    errors = validate_package(package)

    assert (
        "Package dependencies must be a list."
        in errors
    )


def test_empty_dependency():

    package = Package(
        name="test",
        version="1.0.0",
        dependencies=["requests", ""],
    )

    errors = validate_package(package)

    assert (
        "Package dependencies must contain "
        "non-empty strings."
        in errors
    )


def test_invalid_metadata():

    package = Package(
        name="test",
        version="1.0.0",
        metadata=[],
    )

    errors = validate_package(package)

    assert (
        "Package metadata must be a dictionary."
        in errors
    )


def test_default_values():

    package = Package(
        name="test",
        version="1.0.0",
    )

    assert package.description == ""
    assert package.dependencies == []
    assert package.metadata == {}