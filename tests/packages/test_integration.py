from jarvis.packages.api import Package
from jarvis.packages.manager import PackageManager
from jarvis.packages import integration


def test_package_from_data():
    data = {
        "name": "test-package",
        "version": "1.0.0",
        "description": "Test package",
        "dependencies": ["core"],
        "metadata": {
            "author": "JARVIS",
        },
        "entry_points": {
            "test": "test.main",
        },
    }

    package = integration.package_from_data(data)

    assert isinstance(package, Package)
    assert package.name == "test-package"
    assert package.version == "1.0.0"
    assert package.dependencies == ["core"]
    assert package.metadata["author"] == "JARVIS"
    assert package.entry_points["test"] == "test.main"


def test_package_from_data_invalid():
    try:
        integration.package_from_data(
            "invalid"
        )
    except TypeError:
        pass
    else:
        assert False


def test_verify_package_manager():
    manager = PackageManager()

    assert (
        integration.verify_package_manager(
            manager
        )
        == []
    )


def test_verify_package_manager_invalid():
    errors = (
        integration.verify_package_manager(
            None
        )
    )

    assert errors


def test_package_status(
    tmp_path,
    monkeypatch,
):
    import jarvis.packages.manager as manager_module
    import jarvis.packages.registry as registry

    monkeypatch.setattr(
        manager_module,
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

    manager = PackageManager()

    manager.install(
        Package(
            name="test-package",
            version="1.0.0",
        )
    )

    status = (
        integration.get_package_status(
            "test-package"
        )
    )

    assert status.name == "test-package"
    assert status.installed is True
    assert status.missing_dependencies == []


def test_package_summary(
    tmp_path,
    monkeypatch,
):
    import jarvis.packages.manager as manager_module
    import jarvis.packages.registry as registry

    monkeypatch.setattr(
        manager_module,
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

    manager = PackageManager()

    manager.install(
        Package(
            name="test-package",
            version="1.0.0",
        )
    )

    summary = (
        integration.package_summary(
            "test-package"
        )
    )

    assert summary["name"] == "test-package"
    assert summary["installed"] is True
    assert summary["missing_dependencies"] == []
    assert summary["ready"] is True


def test_missing_package_state(
    tmp_path,
    monkeypatch,
):
    import jarvis.packages.registry as registry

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

    errors = (
        integration.validate_package_state(
            "missing"
        )
    )

    assert errors


def test_missing_package_not_ready(
    tmp_path,
    monkeypatch,
):
    import jarvis.packages.registry as registry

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

    assert (
        integration.package_is_ready(
            "missing"
        )
        is False
    )