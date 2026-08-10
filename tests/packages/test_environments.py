from jarvis.packages import environments


def setup_environment(
    tmp_path,
    monkeypatch,
):
    jarvis_dir = tmp_path / ".jarvis"
    environments_dir = (
        jarvis_dir / "environments"
    )

    monkeypatch.setattr(
        environments,
        "JARVIS_DIR",
        jarvis_dir,
    )

    monkeypatch.setattr(
        environments,
        "ENVIRONMENTS_DIR",
        environments_dir,
    )

    monkeypatch.setattr(
        environments,
        "CURRENT_ENV_FILE",
        jarvis_dir
        / "current-environment.json",
    )


def test_create_environment(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    success, message = (
        environments.create_environment(
            "development"
        )
    )

    assert success
    assert "development" in message
    assert environments.environment_exists(
        "development"
    )


def test_duplicate_environment(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    environments.create_environment(
        "development"
    )

    success, _ = (
        environments.create_environment(
            "development"
        )
    )

    assert not success


def test_invalid_environment_name(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    success, _ = (
        environments.create_environment(
            ""
        )
    )

    assert not success


def test_list_environments(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    environments.create_environment(
        "development"
    )

    environments.create_environment(
        "testing"
    )

    assert environments.list_environments() == [
        "development",
        "testing",
    ]


def test_open_environment(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    environments.create_environment(
        "development"
    )

    success, _ = (
        environments.open_environment(
            "development"
        )
    )

    assert success
    assert (
        environments.get_current_environment()
        == "development"
    )


def test_open_missing_environment(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    success, _ = (
        environments.open_environment(
            "missing"
        )
    )

    assert not success


def test_close_environment(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    environments.create_environment(
        "development"
    )

    environments.open_environment(
        "development"
    )

    success, _ = (
        environments.close_environment()
    )

    assert success
    assert (
        environments.get_current_environment()
        is None
    )


def test_delete_environment(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    environments.create_environment(
        "development"
    )

    success, _ = (
        environments.delete_environment(
            "development"
        )
    )

    assert success
    assert not environments.environment_exists(
        "development"
    )


def test_cannot_delete_active_environment(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    environments.create_environment(
        "development"
    )

    environments.open_environment(
        "development"
    )

    success, _ = (
        environments.delete_environment(
            "development"
        )
    )

    assert not success
    assert environments.environment_exists(
        "development"
    )


def test_delete_active_environment_with_force(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    environments.create_environment(
        "development"
    )

    environments.open_environment(
        "development"
    )

    success, _ = (
        environments.delete_environment(
            "development",
            force=True,
        )
    )

    assert success
    assert (
        environments.get_current_environment()
        is None
    )


def test_environment_info(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    environments.create_environment(
        "development"
    )

    info = (
        environments.get_environment_info(
            "development"
        )
    )

    assert info is not None
    assert info["name"] == "development"
    assert info["version"] == 1
    assert info["package_count"] == 0
    assert info["locked_package_count"] == 0


def test_environment_paths(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    environments.create_environment(
        "development"
    )

    paths = (
        environments.get_environment_paths(
            "development"
        )
    )

    assert paths is not None
    assert paths["root"].exists()
    assert paths["metadata"].exists()
    assert paths["registry"].exists()
    assert paths["lock"].exists()


def test_environment_isolation(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    environments.create_environment(
        "development"
    )

    environments.create_environment(
        "testing"
    )

    dev_paths = (
        environments.get_environment_paths(
            "development"
        )
    )

    test_paths = (
        environments.get_environment_paths(
            "testing"
        )
    )

    assert (
        dev_paths["registry"]
        != test_paths["registry"]
    )

    assert (
        dev_paths["lock"]
        != test_paths["lock"]
    )