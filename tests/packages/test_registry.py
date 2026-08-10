# tests/packages/test_registry.py

import json

from jarvis.packages import registry


def test_registry_created(tmp_path, monkeypatch):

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

    registry.ensure_registry()

    assert registry.REGISTRY_FILE.exists()

    data = registry.load_registry()

    assert data == {
        "packages": {}
    }


def test_register_package(tmp_path, monkeypatch):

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

    registry.register_package(
        name="test-package",
        version="1.0.0",
        description="Test package",
        dependencies=["requests"],
        metadata={
            "author": "JARVIS"
        },
    )

    package = registry.get_package(
        "test-package"
    )

    assert package["version"] == "1.0.0"
    assert package["description"] == "Test package"
    assert package["dependencies"] == ["requests"]
    assert package["metadata"]["author"] == "JARVIS"


def test_is_installed(tmp_path, monkeypatch):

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

    assert not registry.is_installed(
        "test-package"
    )

    registry.register_package(
        "test-package",
        "1.0.0",
    )

    assert registry.is_installed(
        "test-package"
    )


def test_unregister_package(tmp_path, monkeypatch):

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

    registry.register_package(
        "test-package",
        "1.0.0",
    )

    assert registry.unregister_package(
        "test-package"
    )

    assert not registry.is_installed(
        "test-package"
    )


def test_unregister_missing_package(
    tmp_path,
    monkeypatch,
):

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

    assert not registry.unregister_package(
        "missing"
    )


def test_list_packages(tmp_path, monkeypatch):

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

    registry.register_package(
        "one",
        "1.0.0",
    )

    registry.register_package(
        "two",
        "2.0.0",
    )

    packages = registry.list_packages()

    assert "one" in packages
    assert "two" in packages


def test_corrupt_registry(
    tmp_path,
    monkeypatch,
):

    monkeypatch.setattr(
        registry,
        "PACKAGE_DIR",
        tmp_path,
    )

    registry_file = tmp_path / "packages.json"

    monkeypatch.setattr(
        registry,
        "REGISTRY_FILE",
        registry_file,
    )

    tmp_path.mkdir(
        parents=True,
        exist_ok=True,
    )

    registry_file.write_text(
        "{invalid json",
        encoding="utf-8",
    )

    data = registry.load_registry()

    assert data == {
        "packages": {}
    }


def test_invalid_registry_structure(
    tmp_path,
    monkeypatch,
):

    monkeypatch.setattr(
        registry,
        "PACKAGE_DIR",
        tmp_path,
    )

    registry_file = tmp_path / "packages.json"

    monkeypatch.setattr(
        registry,
        "REGISTRY_FILE",
        registry_file,
    )

    registry_file.write_text(
        json.dumps(
            {
                "packages": []
            }
        ),
        encoding="utf-8",
    )

    data = registry.load_registry()

    assert data == {
        "packages": {}
    }