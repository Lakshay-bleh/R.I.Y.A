# tests/packages/test_upgrades.py

from jarvis.packages import registry
from jarvis.packages.upgrades import (
    get_available_version,
    check_update,
    check_updates,
    should_update,
)


def setup_environment(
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


def test_should_update():

    assert should_update(
        "1.0.0",
        "2.0.0",
    )

    assert not should_update(
        "2.0.0",
        "1.0.0",
    )

    assert not should_update(
        "1.0.0",
        "1.0.0",
    )


def test_missing_installed_package(
    tmp_path,
    monkeypatch,
):

    setup_environment(
        tmp_path,
        monkeypatch,
    )

    success, result = (
        check_update("missing")
    )

    assert not success
    assert "not installed" in result


def test_available_version(
    tmp_path,
    monkeypatch,
):

    setup_environment(
        tmp_path,
        monkeypatch,
    )

    repository = tmp_path / "repo.json"

    repository.write_text(
        """
{
    "packages": [
        {
            "name": "test-package",
            "version": "2.0.0"
        }
    ]
}
""",
        encoding="utf-8",
    )

    from jarvis.packages import repositories

    monkeypatch.setattr(
        repositories,
        "JARVIS_DIR",
        tmp_path,
    )

    monkeypatch.setattr(
        repositories,
        "REPOSITORY_FILE",
        tmp_path / "repositories.json",
    )

    repositories.add_repository(
        "local",
        f"file://{repository}",
    )

    success, version = (
        get_available_version(
            "test-package",
            "local",
        )
    )

    assert success
    assert version == "2.0.0"


def test_check_update(
    tmp_path,
    monkeypatch,
):

    setup_environment(
        tmp_path,
        monkeypatch,
    )

    registry.register_package(
        "test-package",
        "1.0.0",
    )

    from jarvis.packages import repositories

    monkeypatch.setattr(
        repositories,
        "JARVIS_DIR",
        tmp_path,
    )

    monkeypatch.setattr(
        repositories,
        "REPOSITORY_FILE",
        tmp_path / "repositories.json",
    )

    repository = tmp_path / "repo.json"

    repository.write_text(
        """
{
    "packages": [
        {
            "name": "test-package",
            "version": "2.0.0",
            "description": "Test package"
        }
    ]
}
""",
        encoding="utf-8",
    )

    repositories.add_repository(
        "local",
        f"file://{repository}",
    )

    success, result = check_update(
        "test-package",
        "local",
    )

    assert success
    assert result["name"] == "test-package"
    assert result["current"] == "1.0.0"
    assert result["available"] == "2.0.0"
    assert result["status"] == "update-available"


def test_check_updates(
    tmp_path,
    monkeypatch,
):

    setup_environment(
        tmp_path,
        monkeypatch,
    )

    registry.register_package(
        "old-package",
        "1.0.0",
    )

    registry.register_package(
        "current-package",
        "2.0.0",
    )

    from jarvis.packages import repositories

    monkeypatch.setattr(
        repositories,
        "JARVIS_DIR",
        tmp_path,
    )

    monkeypatch.setattr(
        repositories,
        "REPOSITORY_FILE",
        tmp_path / "repositories.json",
    )

    repository = tmp_path / "repo.json"

    repository.write_text(
        """
{
    "packages": [
        {
            "name": "old-package",
            "version": "2.0.0"
        },
        {
            "name": "current-package",
            "version": "2.0.0"
        }
    ]
}
""",
        encoding="utf-8",
    )

    repositories.add_repository(
        "local",
        f"file://{repository}",
    )

    results = check_updates(
        "local"
    )

    assert len(results) == 1
    assert results[0]["name"] == "old-package"
    assert results[0]["current"] == "1.0.0"
    assert results[0]["available"] == "2.0.0"