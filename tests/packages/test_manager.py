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


def test_install_package(tmp_path, monkeypatch):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    package = Package(
        name="test-package",
        version="1.0.0",
        description="Test package",
        dependencies=["requests"],
        metadata={
            "author": "JARVIS",
        },
    )

    success, message = manager.install(package)

    assert success
    assert "installed" in message

    assert manager.info(
        "test-package"
    ) is not None


def test_install_duplicate(tmp_path, monkeypatch):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    package = Package(
        name="test-package",
        version="1.0.0",
    )

    first, _ = manager.install(package)

    second, message = manager.install(package)

    assert first
    assert not second
    assert "already installed" in message


def test_install_invalid_package(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    package = Package(
        name="",
        version="1.0.0",
    )

    success, message = manager.install(package)

    assert not success
    assert message


def test_install_without_dependency_check(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    package = Package(
        name="app",
        version="1.0.0",
        dependencies=[
            "missing",
        ],
    )

    success, _ = manager.install(package)

    assert success


def test_install_with_missing_dependencies(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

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


def test_install_with_dependencies(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    core = Package(
        name="core",
        version="1.0.0",
    )

    app = Package(
        name="app",
        version="1.0.0",
        dependencies=[
            "core",
        ],
    )

    success, _ = manager.install(core)

    assert success

    success, _ = manager.install(
        app,
        check_dependencies=True,
    )

    assert success


def test_info(tmp_path, monkeypatch):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    package = Package(
        name="test-package",
        version="1.0.0",
        description="Test",
    )

    manager.install(package)

    info = manager.info(
        "test-package"
    )

    assert info is not None
    assert info.name == "test-package"
    assert info.version == "1.0.0"
    assert info.description == "Test"


def test_info_missing_package(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    info = manager.info(
        "missing"
    )

    assert info is None


def test_list(tmp_path, monkeypatch):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    manager.install(
        Package(
            name="one",
            version="1.0.0",
        )
    )

    manager.install(
        Package(
            name="two",
            version="2.0.0",
        )
    )

    packages = manager.list()

    assert "one" in packages
    assert "two" in packages


def test_uninstall(tmp_path, monkeypatch):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    manager.install(
        Package(
            name="test-package",
            version="1.0.0",
        )
    )

    success, message = manager.uninstall(
        "test-package"
    )

    assert success
    assert "uninstalled" in message

    assert manager.info(
        "test-package"
    ) is None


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


def test_package_directory_created(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    assert (
        tmp_path / "packages"
    ).exists()


def test_install_creates_package_directory(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    manager.install(
        Package(
            name="test-package",
            version="1.0.0",
        )
    )

    assert (
        tmp_path
        / "packages"
        / "test-package"
    ).exists()


def test_uninstall_removes_package_directory(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    manager.install(
        Package(
            name="test-package",
            version="1.0.0",
        )
    )

    package_path = (
        tmp_path
        / "packages"
        / "test-package"
    )

    assert package_path.exists()

    success, _ = manager.uninstall(
        "test-package"
    )

    assert success
    assert not package_path.exists()


def test_multiple_packages(
    tmp_path,
    monkeypatch,
):
    setup_environment(tmp_path, monkeypatch)

    manager = PackageManager()

    for name in [
        "alpha",
        "beta",
        "gamma",
    ]:
        success, _ = manager.install(
            Package(
                name=name,
                version="1.0.0",
            )
        )

        assert success

    packages = manager.list()

    assert "alpha" in packages
    assert "beta" in packages
    assert "gamma" in packages