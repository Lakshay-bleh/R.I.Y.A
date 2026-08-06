"""Smoke tests: importing these must work on Linux, macOS and Windows alike.

The previous version ran `subprocess.run(["clear"])` at import time, which
raised FileNotFoundError on Windows because `clear` does not exist there.
"""

import platform


def test_platform_is_detected():
    assert platform.system() in {"Linux", "Darwin", "Windows"}


def test_every_command_module_imports():
    # Catches a missing dependency or a bad import path before we ship a
    # binary that would crash on first launch.
    from jarvis.core.registry import commands

    assert "help" in commands
    assert "exit" in commands
    assert all(callable(fn) for fn in commands.values())


def test_version_is_available_without_git():
    from jarvis import __version__

    assert __version__


def test_mkdir_creates_nested_directory(tmp_path):
    # Regression: mkdir passed `parent=True` to Path.mkdir, which takes
    # `parents`. Creating any directory whose parent did not already exist
    # failed with "unexpected keyword argument 'parent'".
    from jarvis.commands.files.mkdir import mkdir

    target = tmp_path / "a" / "b" / "c"

    mkdir([str(target)])

    assert target.is_dir()


def test_mkdir_creates_single_directory(tmp_path):
    from jarvis.commands.files.mkdir import mkdir

    target = tmp_path / "solo"

    mkdir([str(target)])

    assert target.is_dir()
