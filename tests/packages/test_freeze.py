from jarvis.packages import freeze


def test_freeze_packages(
    monkeypatch,
):
    monkeypatch.setattr(
        freeze,
        "list_packages",
        lambda: {
            "requests": {
                "version": "2.32.0"
            },
            "packaging": {
                "version": "26.3"
            },
        },
    )

    result = freeze.freeze_packages()

    assert result == [
        "packaging==26.3",
        "requests==2.32.0",
    ]


def test_freeze_text(
    monkeypatch,
):
    monkeypatch.setattr(
        freeze,
        "list_packages",
        lambda: {
            "requests": {
                "version": "2.32.0"
            }
        },
    )

    assert (
        freeze.freeze_text()
        == "requests==2.32.0"
    )


def test_empty_freeze(
    monkeypatch,
):
    monkeypatch.setattr(
        freeze,
        "list_packages",
        lambda: {},
    )

    assert freeze.freeze_packages() == []
    assert freeze.freeze_text() == ""