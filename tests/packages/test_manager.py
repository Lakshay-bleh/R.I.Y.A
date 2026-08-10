# tests/packages/test_manager.py

from jarvis.packages.api import Package
from jarvis.packages.manager import (
    PackageManager,
)


def test_install_package(
    tmp_path,
    monkeypatch,
):

    import jarvis.packages.manager as manager
    import jarvis.packages.registry as registry

    package_dir = tmp_path / "packages"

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

    package_manager = PackageManager()

    package = Package(
        name="test-package",
        version="1.0.0",
        description="Test package",
        dependencies=["requests"],
        metadata={
            "author": "JARVIS"
        },
    )

    success, message = package_manager.install(
        package
    )

    assert success
    assert "installed" in message

    assert (
        package_dir / "test-package"
    ).exists()


def test_install_duplicate(
    tmp_path,
    monkeypatch,
):

    import jarvis.packages.manager as manager
    import jarvis.packages.registry as registry

    package_dir = tmp_path / "packages"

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

    package_manager = PackageManager()

    package = Package(
        name="test-package",
        version="1.0.0",
    )

    first, _ = package_manager.install(
        package
    )

    second, message = package_manager.install(
        package
    )

    assert first
    assert not second
    assert "already installed" in message


def test_install_invalid_package(
    tmp_path,
    monkeypatch,
):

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

    package_manager = PackageManager()

    package = Package(
        name="",
        version="1.0.0",
    )

    success, message = package_manager.install(
        package
    )

    assert not success
    assert "Package name" in message


def test_info(
    tmp_path,
    monkeypatch,
):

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

    package_manager = PackageManager()

    package = Package(
        name="test-package",
        version="1.0.0",
        description="Test",
    )

    package_manager.install(package)

    info = package_manager.info(
        "test-package"
    )

    assert info is not None
    assert info["version"] == "1.0.0"
    assert info["description"] == "Test"


def test_info_missing(
    tmp_path,
    monkeypatch,
):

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

    package_manager = PackageManager()

    assert package_manager.info(
        "missing"
    ) is None


def test_list(
    tmp_path,
    monkeypatch,
):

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

    package_manager = PackageManager()

    package_manager.install(
        Package(
            name="one",
            version="1.0.0",
        )
    )

    package_manager.install(
        Package(
            name="two",
            version="2.0.0",
        )
    )

    packages = package_manager.list()

    assert "one" in packages
    assert "two" in packages


def test_uninstall(
    tmp_path,
    monkeypatch,
):

    import jarvis.packages.manager as manager
    import jarvis.packages.registry as registry

    package_dir = tmp_path / "packages"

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

    package_manager = PackageManager()

    package_manager.install(
        Package(
            name="test-package",
            version="1.0.0",
        )
    )

    success, message = package_manager.uninstall(
        "test-package"
    )

    assert success
    assert "uninstalled" in message

    assert not (
        package_dir / "test-package"
    ).exists()


def test_uninstall_missing(
    tmp_path,
    monkeypatch,
):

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

    package_manager = PackageManager()

    success, message = package_manager.uninstall(
        "missing"
    )

    assert not success
    assert "not installed" in message