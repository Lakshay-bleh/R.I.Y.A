from jarvis.packages.help import (
    get_package_help,
    package_help_exists,
    format_package_help,
    package_manager_help,
)


def test_get_all_package_help():
    result = get_package_help()

    assert isinstance(result, dict)

    assert "install" in result
    assert "uninstall" in result
    assert "info" in result
    assert "list" in result


def test_get_install_help():
    result = get_package_help("install")

    assert result is not None
    assert "description" in result
    assert "usage" in result
    assert "examples" in result


def test_get_uninstall_help():
    result = get_package_help("uninstall")

    assert result is not None
    assert "uninstall" in result["usage"]


def test_get_info_help():
    result = get_package_help("info")

    assert result is not None
    assert "info" in result["usage"]


def test_get_list_help():
    result = get_package_help("list")

    assert result is not None
    assert "list" in result["usage"]


def test_missing_help():
    assert get_package_help("missing") is None


def test_invalid_help_command():
    assert get_package_help(None) == get_package_help()
    assert get_package_help(123) is None


def test_package_help_exists():
    assert package_help_exists("install")
    assert package_help_exists("uninstall")
    assert package_help_exists("info")
    assert package_help_exists("list")


def test_package_help_does_not_exist():
    assert not package_help_exists("missing")


def test_package_help_invalid_type():
    assert not package_help_exists(None)
    assert not package_help_exists(123)


def test_format_all_help():
    result = format_package_help()

    assert isinstance(result, str)

    assert "JARVIS Package Manager" in result
    assert "install" in result
    assert "uninstall" in result
    assert "info" in result
    assert "list" in result


def test_format_command_help():
    result = format_package_help("install")

    assert "Command: install" in result
    assert "Description:" in result
    assert "Usage:" in result
    assert "Examples:" in result


def test_format_missing_command():
    result = format_package_help("missing")

    assert "No help available" in result


def test_package_manager_help():
    result = package_manager_help()

    assert isinstance(result, str)
    assert "JARVIS Package Manager" in result