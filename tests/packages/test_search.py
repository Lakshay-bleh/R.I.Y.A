# tests/packages/test_search.py

from jarvis.packages import repositories
from jarvis.packages.search import (
    search,
    format_results,
)


def setup_repository(tmp_path, monkeypatch):
    repository_file = (
        tmp_path / "repositories.json"
    )

    monkeypatch.setattr(
        repositories,
        "JARVIS_DIR",
        tmp_path,
    )

    monkeypatch.setattr(
        repositories,
        "REPOSITORY_FILE",
        repository_file,
    )


def create_repository_file(tmp_path):
    repository = tmp_path / "repo.json"

    repository.write_text(
        """
{
    "packages": [
        {
            "name": "hello-package",
            "version": "1.0.0",
            "description": "A hello world package"
        },
        {
            "name": "calculator",
            "version": "2.0.0",
            "description": "Mathematical calculator"
        },
        {
            "name": "network-tool",
            "version": "1.2.0",
            "description": "Network utilities"
        }
    ]
}
""",
        encoding="utf-8",
    )

    return repository


def test_search_by_name(
    tmp_path,
    monkeypatch,
):

    setup_repository(
        tmp_path,
        monkeypatch,
    )

    repository = create_repository_file(
        tmp_path
    )

    success, message = (
        repositories.add_repository(
            "local",
            f"file://{repository}",
        )
    )

    assert success
    assert "added" in message

    success, results = search(
        "calculator"
    )

    assert success
    assert len(results) == 1
    assert results[0]["name"] == "calculator"
    assert results[0]["repository"] == "local"


def test_search_by_description(
    tmp_path,
    monkeypatch,
):

    setup_repository(
        tmp_path,
        monkeypatch,
    )

    repository = create_repository_file(
        tmp_path
    )

    repositories.add_repository(
        "local",
        f"file://{repository}",
    )

    success, results = search(
        "network"
    )

    assert success
    assert len(results) == 1
    assert results[0]["name"] == "network-tool"


def test_search_case_insensitive(
    tmp_path,
    monkeypatch,
):

    setup_repository(
        tmp_path,
        monkeypatch,
    )

    repository = create_repository_file(
        tmp_path
    )

    repositories.add_repository(
        "local",
        f"file://{repository}",
    )

    success, results = search(
        "CALCULATOR"
    )

    assert success
    assert len(results) == 1
    assert results[0]["name"] == "calculator"


def test_search_no_results(
    tmp_path,
    monkeypatch,
):

    setup_repository(
        tmp_path,
        monkeypatch,
    )

    repository = create_repository_file(
        tmp_path
    )

    repositories.add_repository(
        "local",
        f"file://{repository}",
    )

    success, results = search(
        "does-not-exist"
    )

    assert success
    assert results == []


def test_search_empty_query(
    tmp_path,
    monkeypatch,
):

    setup_repository(
        tmp_path,
        monkeypatch,
    )

    success, message = search("")

    assert not success
    assert message == (
        "Search query cannot be empty."
    )


def test_disabled_repository_not_searched(
    tmp_path,
    monkeypatch,
):

    setup_repository(
        tmp_path,
        monkeypatch,
    )

    repository = create_repository_file(
        tmp_path
    )

    repositories.add_repository(
        "local",
        f"file://{repository}",
        enabled=False,
    )

    success, results = search(
        "calculator"
    )

    assert success
    assert results == []


def test_format_empty_results():

    assert (
        format_results([])
        == "No packages found."
    )


def test_format_results():

    results = [
        {
            "name": "calculator",
            "version": "2.0.0",
            "description": "Mathematical calculator",
            "repository": "local",
        }
    ]

    output = format_results(
        results
    )

    assert "calculator" in output
    assert "2.0.0" in output
    assert "Mathematical calculator" in output
    assert "local" in output