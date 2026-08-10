# tests/packages/test_manager_dependencies.py

from jarvis.packages.api import Package
from jarvis.packages.manager import PackageManager
from jarvis.packages import registry


def setup_environment(
    tmp_path,
    monkeypatch,
):

    import jarvis.packages.manager as manager

    package_dir = (
        tmp_path / "packages"
    )

    monkeypatch.setattr(
        manager,
        "PACKAGE_DIR",
        package_dir,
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

    return package_dir


def test_install_with_missing_dependencies(
    tmp_path,
    monkeypatch,
):

    setup_environment(
        tmp_path,
        monkeypatch,
    )

    manager = PackageManager()

    package = Package(
        name="app",
        version="1.0.0",
        dependencies=[
            "missing",
        ],
    )

    success, message = manager.install(
        package,
        check_dependencies=True,
    )

    assert not success
    assert "Missing dependencies" in message
    assert "missing" in message


def test_install_with_dependencies(
    tmp_path,
    monkeypatch,
):

    setup_environment(
        tmp_path,
        monkeypatch,
    )

    manager = PackageManager()

    manager.install(
        Package(
            name="core",
            version="1.0.0",
        )
    )

    success, message = manager.install(
        Package(
            name="app",
            version="1.0.0",
            dependencies=[
                "core",
            ],
        ),
        check_dependencies=True,
    )

    assert success
    assert "installed" in message


def test_install_without_dependency_check(
    tmp_path,
    monkeypatch,
):

    setup_environment(
        tmp_path,
        monkeypatch,
    )

    manager = PackageManager()

    success, _ = manager.install(
        Package(
            name="app",
            version="1.0.0",
            dependencies=[
                "missing",
            ],
        )
    )

    assert success