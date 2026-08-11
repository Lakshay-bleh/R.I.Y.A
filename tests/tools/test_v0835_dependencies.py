import pytest

from riya.tools.dependencies import (
    DependencyContainer,
    ToolDependencies,
    inject,
)


def test_dependencies_start_empty():
    deps = ToolDependencies()

    assert deps.values == {}


def test_set_dependency():
    deps = ToolDependencies()

    result = deps.set(
        "database",
        "fake-db",
    )

    assert result is deps
    assert deps.get("database") == "fake-db"


def test_get_missing_dependency():
    deps = ToolDependencies()

    assert deps.get("missing") is None
    assert deps.get(
        "missing",
        "fallback",
    ) == "fallback"


def test_require_dependency():
    deps = ToolDependencies()

    deps.set(
        "database",
        "fake-db",
    )

    assert deps.require(
        "database"
    ) == "fake-db"


def test_require_missing_dependency():
    deps = ToolDependencies()

    with pytest.raises(KeyError):
        deps.require("database")


def test_has_dependency():
    deps = ToolDependencies()

    deps.set(
        "database",
        "fake-db",
    )

    assert deps.has("database")
    assert not deps.has("cache")


def test_remove_dependency():
    deps = ToolDependencies()

    deps.set(
        "database",
        "fake-db",
    )

    deps.remove("database")

    assert not deps.has("database")


def test_clear_dependencies():
    deps = ToolDependencies()

    deps.set("database", "db")
    deps.set("cache", "cache")

    deps.clear()

    assert deps.values == {}


def test_copy_dependencies():
    deps = ToolDependencies()

    deps.set(
        "database",
        "fake-db",
    )

    copied = deps.copy()

    assert copied is not deps
    assert copied.values == deps.values


def test_container_register():
    container = DependencyContainer()

    result = container.register(
        "database",
        "fake-db",
    )

    assert result is container
    assert container.resolve(
        "database"
    ) == "fake-db"


def test_container_optional():
    container = DependencyContainer()

    assert container.optional(
        "missing",
        "fallback",
    ) == "fallback"


def test_container_contains():
    container = DependencyContainer()

    container.register(
        "database",
        "db",
    )

    assert container.contains(
        "database"
    )


def test_container_remove():
    container = DependencyContainer()

    container.register(
        "database",
        "db",
    )

    container.remove("database")

    assert not container.contains(
        "database"
    )


def test_container_clear():
    container = DependencyContainer()

    container.register(
        "database",
        "db",
    )

    container.clear()

    assert not container.contains(
        "database"
    )


def test_inject_dependency():
    dependencies = DependencyContainer()

    dependencies.register(
        "database",
        "fake-db",
    )

    def tool(database):
        return database

    injected = inject(
        tool,
        dependencies,
    )

    assert injected() == "fake-db"


def test_inject_multiple_dependencies():
    dependencies = DependencyContainer()

    dependencies.register(
        "database",
        "db",
    )

    dependencies.register(
        "cache",
        "cache",
    )

    def tool(database, cache):
        return database, cache

    injected = inject(
        tool,
        dependencies,
    )

    assert injected() == (
        "db",
        "cache",
    )


def test_set_rejects_non_string_name():
    deps = ToolDependencies()

    with pytest.raises(TypeError):
        deps.set(123, "value")


def test_set_rejects_empty_name():
    deps = ToolDependencies()

    with pytest.raises(ValueError):
        deps.set("", "value")


def test_register_rejects_empty_name():
    container = DependencyContainer()

    with pytest.raises(ValueError):
        container.register(
            "",
            "value",
        )


def test_inject_rejects_non_callable():
    dependencies = DependencyContainer()

    with pytest.raises(TypeError):
        inject(
            "not callable",
            dependencies,
        )