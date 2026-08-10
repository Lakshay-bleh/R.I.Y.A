"""User plugins written before the JARVIS -> RIYA rename keep working."""

import pytest

from riya.plugins import discovery
from riya.plugins.discovery import migrate_legacy_imports

LEGACY = """from jarvis.plugins.api import Plugin, PluginContext, Command


class HelloPlugin(Plugin):
    @property
    def name(self):
        return "hello_world"
"""


@pytest.fixture
def plugin_file(tmp_path):
    directory = tmp_path / "hello_world"
    directory.mkdir()
    path = directory / "plugin.py"
    path.write_text(LEGACY, encoding="utf-8")
    return path


def test_legacy_import_is_rewritten(plugin_file, capsys):
    # Without this the plugin dies with "No module named 'jarvis'" and the
    # user's plugin silently vanishes after upgrading.
    assert migrate_legacy_imports(plugin_file) is True

    text = plugin_file.read_text(encoding="utf-8")

    assert "from riya.plugins.api import" in text
    assert "jarvis" not in text
    assert "Migrated plugin 'hello_world'" in capsys.readouterr().out


def test_original_is_backed_up(plugin_file):
    migrate_legacy_imports(plugin_file)

    backup = plugin_file.with_suffix(".py.bak")

    assert backup.exists()
    assert backup.read_text(encoding="utf-8") == LEGACY


def test_already_migrated_file_is_untouched(plugin_file):
    migrate_legacy_imports(plugin_file)
    after_first = plugin_file.read_text(encoding="utf-8")

    assert migrate_legacy_imports(plugin_file) is False
    assert plugin_file.read_text(encoding="utf-8") == after_first


def test_backup_is_not_overwritten_on_a_second_run(plugin_file):
    migrate_legacy_imports(plugin_file)
    backup = plugin_file.with_suffix(".py.bak")

    plugin_file.write_text(LEGACY, encoding="utf-8")
    migrate_legacy_imports(plugin_file)

    assert backup.read_text(encoding="utf-8") == LEGACY


def test_unrelated_word_is_not_rewritten(tmp_path):
    # Only module references are rewritten, not prose that happens to mention
    # the old name.
    path = tmp_path / "plugin.py"
    path.write_text('# ported from jarvis by hand\nx = "jarvis"\n', encoding="utf-8")

    assert migrate_legacy_imports(path) is False
    assert "jarvis" in path.read_text(encoding="utf-8")


def test_migrated_plugin_actually_imports(tmp_path, monkeypatch, capsys):
    """End to end: a legacy plugin is discovered and loaded after migration."""

    root = tmp_path / "plugins"
    root.mkdir()
    monkeypatch.setattr(discovery, "USER_PLUGIN_DIR", root)

    directory = root / "legacy_demo"
    directory.mkdir()
    (directory / "__init__.py").write_text("", encoding="utf-8")
    (directory / "plugin.py").write_text(
        "from jarvis.plugins.api import Plugin\n\n\n"
        "class LegacyDemoPlugin(Plugin):\n"
        "    @property\n"
        "    def name(self):\n"
        "        return 'legacy_demo'\n\n"
        "    @property\n"
        "    def version(self):\n"
        "        return '1.0.0'\n\n"
        "    @property\n"
        "    def description(self):\n"
        "        return 'demo'\n\n"
        "    def setup(self, context):\n"
        "        pass\n",
        encoding="utf-8",
    )

    found = [cls() for cls in discovery.discover_user_plugins()]

    assert "legacy_demo" in [p.name for p in found]
    assert "No module named" not in capsys.readouterr().out
