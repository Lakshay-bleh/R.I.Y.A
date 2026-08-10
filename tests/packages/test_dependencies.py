# tests/packages/test_dependencies.py

from jarvis.packages import dependencies
from jarvis.packages import registry


def setup_registry(tmp_path, monkeypatch):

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


def test_get_dependencies(
    tmp_path,
    monkeypatch,
):

    setup_registry(
        tmp_path,
        monkeypatch,
    )

    registry.register_package(
        name="app",
        version="1.0.0",
        dependencies=[
            "core",
            "utils",
        ],
    )

    result = dependencies.get_dependencies(
        "app"
    )

    assert result == [
        "core",
        "utils",
    ]


def test_missing_package_dependencies(
    tmp_path,
    monkeypatch,
):

    setup_registry(
        tmp_path,
        monkeypatch,
    )

    assert (
        dependencies.get_dependencies(
            "missing"
        )
        is None
    )


def test_find_missing_dependencies(
    tmp_path,
    monkeypatch,
):

    setup_registry(
        tmp_path,
        monkeypatch,
    )

    registry.register_package(
        "app",
        "1.0.0",
        dependencies=[
            "core",
            "utils",
        ],
    )

    registry.register_package(
        "core",
        "1.0.0",
    )

    missing = (
        dependencies.find_missing_dependencies(
            "app"
        )
    )

    assert missing == ["utils"]


def test_no_missing_dependencies(
    tmp_path,
    monkeypatch,
):

    setup_registry(
        tmp_path,
        monkeypatch,
    )

    registry.register_package(
        "core",
        "1.0.0",
    )

    registry.register_package(
        "app",
        "1.0.0",
        dependencies=["core"],
    )

    missing = (
        dependencies.find_missing_dependencies(
            "app"
        )
    )

    assert missing == []


def test_dependency_exists(
    tmp_path,
    monkeypatch,
):

    setup_registry(
        tmp_path,
        monkeypatch,
    )

    registry.register_package(
        "app",
        "1.0.0",
        dependencies=["core"],
    )

    assert dependencies.dependency_exists(
        "app",
        "core",
    )

    assert not dependencies.dependency_exists(
        "app",
        "missing",
    )


def test_dependency_graph(
    tmp_path,
    monkeypatch,
):

    setup_registry(
        tmp_path,
        monkeypatch,
    )

    registry.register_package(
        "core",
        "1.0.0",
    )

    registry.register_package(
        "utils",
        "1.0.0",
        dependencies=["core"],
    )

    registry.register_package(
        "app",
        "1.0.0",
        dependencies=[
            "utils",
        ],
    )

    graph = dependencies.dependency_graph(
        "app"
    )

    assert graph == {
        "app": ["utils"],
        "utils": ["core"],
        "core": [],
    }


def test_resolve_dependencies(
    tmp_path,
    monkeypatch,
):

    setup_registry(
        tmp_path,
        monkeypatch,
    )

    registry.register_package(
        "core",
        "1.0.0",
    )

    registry.register_package(
        "utils",
        "1.0.0",
        dependencies=["core"],
    )

    registry.register_package(
        "app",
        "1.0.0",
        dependencies=["utils"],
    )

    success, result = (
        dependencies.resolve_dependencies(
            "app"
        )
    )

    assert success
    assert result == [
        "core",
        "utils",
        "app",
    ]


def test_dependency_cycle(
    tmp_path,
    monkeypatch,
):

    setup_registry(
        tmp_path,
        monkeypatch,
    )

    registry.register_package(
        "a",
        "1.0.0",
        dependencies=["b"],
    )

    registry.register_package(
        "b",
        "1.0.0",
        dependencies=["a"],
    )

    success, result = (
        dependencies.resolve_dependencies(
            "a"
        )
    )

    assert not success
    assert "Dependency cycle detected" in result


def test_recursive_missing_dependencies(
    tmp_path,
    monkeypatch,
):

    setup_registry(
        tmp_path,
        monkeypatch,
    )

    registry.register_package(
        "core",
        "1.0.0",
        dependencies=["missing-core"],
    )

    registry.register_package(
        "app",
        "1.0.0",
        dependencies=["core"],
    )

    missing = (
        dependencies
        .find_missing_dependencies_recursive(
            "app"
        )
    )

    assert missing == ["missing-core"]


def test_recursive_no_missing_dependencies(
    tmp_path,
    monkeypatch,
):

    setup_registry(
        tmp_path,
        monkeypatch,
    )

    registry.register_package(
        "core",
        "1.0.0",
    )

    registry.register_package(
        "app",
        "1.0.0",
        dependencies=["core"],
    )

    missing = (
        dependencies
        .find_missing_dependencies_recursive(
            "app"
        )
    )

    assert missing == []