import pytest

from jarvis.packages.api import Package
from jarvis.packages.manager import PackageManager


def setup_environment(tmp_path, monkeypatch):
    import jarvis.packages.manager as manager
    import jarvis.packages.registry as registry

    monkeypatch.setattr(
        manager,
        "PACKAGE_DIR",
        tmp_path / "packages",
    )

    monkeypatch.setattr(
        registry,
        "PACKAGE_DIR",
        tmp_path,
    )

    monkeypatch.setattr(
        registry,
        "REGISTRY_FILE",
        tmp_path / "packages.json",
    )


def test_install_invalid_type(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    success, message = manager.install(
        "not a package"
    )

    assert not success
    assert message


def test_install_empty_name(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    success, message = manager.install(
        Package(
            name="",
            version="1.0.0",
        )
    )

    assert not success
    assert message


def test_install_empty_version(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    success, message = manager.install(
        Package(
            name="test",
            version="",
        )
    )

    assert not success
    assert message


def test_install_missing_dependency(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    success, message = manager.install(
        Package(
            name="app",
            version="1.0.0",
            dependencies=["missing"],
        ),
        check_dependencies=True,
    )

    assert not success
    assert "Missing dependencies" in message


def test_install_existing_directory(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    package_dir = (
        tmp_path
        / "packages"
        / "app"
    )

    package_dir.mkdir(
        parents=True
    )

    success, message = manager.install(
        Package(
            name="app",
            version="1.0.0",
        )
    )

    assert not success
    assert message


def test_uninstall_empty_name(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    success, message = manager.uninstall("")

    assert not success
    assert "empty" in message


def test_uninstall_invalid_type(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    success, message = manager.uninstall(None)

    assert not success
    assert "string" in message


def test_uninstall_missing_package(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    success, message = manager.uninstall(
        "missing"
    )

    assert not success
    assert "not installed" in message


def test_info_missing_package(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    assert manager.info("missing") is None


def test_info_empty_name(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    assert manager.info("") is None


def test_info_invalid_type(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    assert manager.info(None) is None


def test_list_does_not_raise(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    packages = manager.list()

    assert isinstance(
        packages,
        dict,
    )