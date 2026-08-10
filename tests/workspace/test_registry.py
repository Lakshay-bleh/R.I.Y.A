from riya.workspace import registry


def setup_registry(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(
        registry,
        "RIYA_DIR",
        tmp_path,
    )

    monkeypatch.setattr(
        registry,
        "REGISTRY_FILE",
        tmp_path
        / "workspaces.json",
    )


def test_registry_creation(
    tmp_path,
    monkeypatch,
):

    setup_registry(
        tmp_path,
        monkeypatch,
    )

    data = registry.load_registry()

    assert "workspaces" in data
    assert data["workspaces"] == {}
    assert data["current"] is None


def test_register_workspace(
    tmp_path,
    monkeypatch,
):

    setup_registry(
        tmp_path,
        monkeypatch,
    )

    registry.register_workspace(
        "test",
        "/tmp/test",
    )

    assert registry.workspace_exists(
        "test"
    )


def test_get_workspace(
    tmp_path,
    monkeypatch,
):

    setup_registry(
        tmp_path,
        monkeypatch,
    )

    registry.register_workspace(
        "test",
        "/tmp/test",
        description="Example",
    )

    data = registry.get_workspace(
        "test"
    )

    assert data["name"] == "test"
    assert data["path"] == "/tmp/test"
    assert data["description"] == "Example"


def test_unregister_workspace(
    tmp_path,
    monkeypatch,
):

    setup_registry(
        tmp_path,
        monkeypatch,
    )

    registry.register_workspace(
        "test",
        "/tmp/test",
    )

    assert registry.unregister_workspace(
        "test"
    )

    assert not registry.workspace_exists(
        "test"
    )


def test_current_workspace(
    tmp_path,
    monkeypatch,
):

    setup_registry(
        tmp_path,
        monkeypatch,
    )

    registry.register_workspace(
        "test",
        "/tmp/test",
    )

    assert registry.set_current_workspace(
        "test"
    )

    assert (
        registry.get_current_workspace_name()
        == "test"
    )


def test_clear_current_workspace(
    tmp_path,
    monkeypatch,
):

    setup_registry(
        tmp_path,
        monkeypatch,
    )

    registry.register_workspace(
        "test",
        "/tmp/test",
    )

    registry.set_current_workspace(
        "test"
    )

    registry.clear_current_workspace()

    assert (
        registry.get_current_workspace_name()
        is None
    )