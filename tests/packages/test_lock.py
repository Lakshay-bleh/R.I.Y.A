from jarvis.packages import lock


def setup_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(
        lock,
        "JARVIS_DIR",
        tmp_path,
    )

    monkeypatch.setattr(
        lock,
        "LOCK_FILE",
        tmp_path / "package-lock.json",
    )


def test_create_lock(
    tmp_path,
    monkeypatch,
):
    setup_lock(
        tmp_path,
        monkeypatch,
    )

    data = lock.create_lock()

    assert data["version"] == 1
    assert data["packages"] == {}

    assert lock.LOCK_FILE.exists()


def test_lock_package(
    tmp_path,
    monkeypatch,
):
    setup_lock(
        tmp_path,
        monkeypatch,
    )

    success, _ = lock.lock_package(
        "requests",
        "2.32.0",
        dependencies=["urllib3"],
    )

    assert success

    package = lock.get_locked_package(
        "requests"
    )

    assert package["version"] == "2.32.0"
    assert package["dependencies"] == [
        "urllib3"
    ]


def test_unlock_package(
    tmp_path,
    monkeypatch,
):
    setup_lock(
        tmp_path,
        monkeypatch,
    )

    lock.lock_package(
        "requests",
        "2.32.0",
    )

    success, _ = lock.unlock_package(
        "requests"
    )

    assert success
    assert not lock.is_locked(
        "requests"
    )


def test_missing_locked_package(
    tmp_path,
    monkeypatch,
):
    setup_lock(
        tmp_path,
        monkeypatch,
    )

    assert lock.get_locked_package(
        "missing"
    ) is None


def test_list_locked_packages(
    tmp_path,
    monkeypatch,
):
    setup_lock(
        tmp_path,
        monkeypatch,
    )

    lock.lock_package(
        "requests",
        "2.32.0",
    )

    lock.lock_package(
        "packaging",
        "26.3",
    )

    packages = lock.list_locked_packages()

    assert "requests" in packages
    assert "packaging" in packages


def test_validate_lock(
    tmp_path,
    monkeypatch,
):
    setup_lock(
        tmp_path,
        monkeypatch,
    )

    errors = lock.validate_lock(
        {
            "version": 1,
            "packages": {
                "requests": {
                    "version": "2.32.0",
                    "dependencies": [],
                    "metadata": {},
                }
            },
        }
    )

    assert errors == []


def test_invalid_lock(
    tmp_path,
    monkeypatch,
):
    setup_lock(
        tmp_path,
        monkeypatch,
    )

    errors = lock.validate_lock(
        {
            "version": "bad",
            "packages": [],
        }
    )

    assert errors


def test_empty_lock(
    tmp_path,
    monkeypatch,
):
    setup_lock(
        tmp_path,
        monkeypatch,
    )

    assert lock.list_locked_packages() == {}