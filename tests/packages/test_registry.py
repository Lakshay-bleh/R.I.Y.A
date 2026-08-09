from jarvis.packages.registry import (
    load_registry,
    save_registry,
    register_package,
    unregister_package,
    is_installed,
    get_package,
    list_packages,
)


def test_registry_loads():
    registry = load_registry()

    assert isinstance(registry, dict)
    assert "packages" in registry
    assert isinstance(registry["packages"], dict)


def test_register_package():
    register_package(
        "test-package",
        "1.0.0",
    )

    assert is_installed("test-package") is True

    package = get_package("test-package")

    assert package["version"] == "1.0.0"

    unregister_package("test-package")


def test_register_dependencies():
    register_package(
        "test-package",
        "1.0.0",
        dependencies=["foo", "bar"],
    )

    package = get_package("test-package")

    assert package["dependencies"] == [
        "foo",
        "bar",
    ]

    unregister_package("test-package")


def test_unregister_package():
    register_package(
        "test-package",
        "1.0.0",
    )

    assert is_installed("test-package") is True

    assert unregister_package(
        "test-package"
    ) is True

    assert is_installed(
        "test-package"
    ) is False


def test_list_packages():
    register_package(
        "test-package",
        "1.0.0",
    )

    packages = list_packages()

    assert "test-package" in packages

    unregister_package("test-package")