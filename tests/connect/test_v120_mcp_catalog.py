import json
import sys
from pathlib import Path

import pytest

from riya.connect import secrets
from riya.connect.manager import ConnectionManager
from riya.connect.store import ConnectionStore
from riya.mcpcat import catalog
from riya.mcpcat.install import InstallError, build_command, collect, install, pick_runner

SERVER = str(Path(__file__).resolve().parent.parent / "fixtures" / "mcp_server.py")
have = lambda *tools: (lambda name: f"/bin/{name}" if name in tools else None)


@pytest.fixture(autouse=True)
def no_keyring(monkeypatch):
    monkeypatch.setattr(secrets, "_keyring", lambda: None)


def test_catalogue_covers_the_requested_servers():
    wanted = ["filesystem", "git", "github", "gitlab", "fetch", "memory", "sequential-thinking", "playwright", "puppeteer",
              "sqlite", "postgres", "mysql", "mongodb", "redis", "slack", "discord", "telegram", "gmail", "gdrive",
              "google-calendar", "google-sheets", "notion", "linear", "atlassian", "sentry", "stripe", "cloudflare", "aws",
              "azure", "gcloud", "kubernetes", "docker", "vercel", "netlify", "supabase", "firebase", "figma", "obsidian",
              "home-assistant", "spotify", "youtube-transcript", "brave-search", "duckduckgo", "zapier", "n8n", "escanor"]

    assert [w for w in wanted if catalog.get(w) is None] == []
    assert len(catalog.CATALOG) >= 60


def test_every_entry_is_runnable_somehow_and_well_formed():
    ids = [e.id for e in catalog.CATALOG]
    assert len(ids) == len(set(ids))

    for e in catalog.CATALOG:
        assert e.title and e.description and e.category
        if e.transport == "http":
            assert e.url.startswith("https://") or e.url.startswith("{url}")
        else:
            assert e.runners(), e.id

        for var in e.env:
            assert var.name.isupper() or "_" in var.name

        placeholders = {p for part in (e.npx + e.uvx + e.docker) for p in __import__("re").findall(r"\{(\w+)\}", part)}
        assert placeholders - {a.name for a in e.args} <= {"env"} or all(p.startswith("env") for p in placeholders - {a.name for a in e.args})


def test_escanor_is_listed_as_a_remote_server():
    entry = catalog.get("escanor")

    assert entry.transport == "http" and entry.url == "https://mcp.escanor.in/"


def test_search_matches_names_descriptions_and_categories():
    assert [e.id for e in catalog.search("sqlite")] == ["sqlite"]
    assert {"slack", "discord", "telegram"} <= {e.id for e in catalog.search("chat")}
    assert len(catalog.search("")) == len(catalog.CATALOG) and catalog.search("zzzzz") == []


def test_runner_choice_follows_what_is_installed():
    assert pick_runner(catalog.get("fetch"), have("uvx")) == "uvx"
    assert pick_runner(catalog.get("filesystem"), have("npx", "docker")) == "npx"
    assert pick_runner(catalog.get("terraform"), have("docker")) == "docker"
    with pytest.raises(InstallError, match="uv"):
        pick_runner(catalog.get("fetch"), have("npx"))


def test_commands_fill_arguments_per_runner():
    fs = catalog.get("filesystem")

    assert build_command(fs, "npx", {"path": "/data"}) == ["npx", "-y", "@modelcontextprotocol/server-filesystem", "/data"]
    assert build_command(catalog.get("git"), "uvx", {"path": "/repo"}) == ["uvx", "mcp-server-git", "--repository", "/repo"]
    docker = build_command(catalog.get("terraform"), "docker", {})
    assert docker[:4] == ["docker", "run", "-i", "--rm"] and docker[-1] == "hashicorp/terraform-mcp-server"


def test_install_stores_keys_in_the_vault_not_in_the_connection_file(tmp_path):
    store = ConnectionStore(tmp_path / "c.json")
    saved = install("slack", store, env={"SLACK_BOT_TOKEN": "xoxb-SECRET-TOKEN-1", "SLACK_TEAM_ID": "T123"},
                    which=have("npx"), interactive=False)
    text = (tmp_path / "c.json").read_text()

    assert "xoxb-SECRET-TOKEN-1" not in text and saved["env_secrets"] == ["SLACK_BOT_TOKEN"]
    assert json.loads(text)["slack"]["env"] == {"SLACK_TEAM_ID": "T123"}  # non-secret settings stay visible
    assert secrets.ScopedVault("mcp.slack").get("SLACK_BOT_TOKEN") == "xoxb-SECRET-TOKEN-1"
    assert json.loads(text)["slack"]["command"][:3] == ["npx", "-y", "@modelcontextprotocol/server-slack"]
    assert json.loads(text)["slack"]["autostart"] is True


def test_install_asks_for_missing_keys_and_arguments_when_interactive(tmp_path):
    store = ConnectionStore(tmp_path / "c.json")
    asked = []
    saved = install("sqlite", store, which=have("uvx"), interactive=True, ask=lambda p: asked.append(p) or "/tmp/x.db")

    assert saved["command"][-1] == "/tmp/x.db" and "db" in asked[0]
    keys = []
    install("brave-search", store, which=have("npx"), interactive=True, ask_secret=lambda p: keys.append(p) or "BSA-key-12345")

    assert "BRAVE_API_KEY" in keys[0] and secrets.ScopedVault("mcp.brave-search").get("BRAVE_API_KEY") == "BSA-key-12345"


def test_install_fails_clearly_without_keys_or_runner_or_entry(tmp_path):
    store = ConnectionStore(tmp_path / "c.json")

    with pytest.raises(InstallError, match="GITHUB_PERSONAL_ACCESS_TOKEN"):
        install("github", store, which=have("npx"), interactive=False)
    with pytest.raises(InstallError, match="--arg db"):
        install("sqlite", store, which=have("uvx"), interactive=False)
    with pytest.raises(InstallError, match="Node"):
        install("memory", store, which=have(), interactive=False)
    with pytest.raises(InstallError, match="No catalogue entry"):
        install("not-a-server", store)


def test_remote_server_is_registered_with_its_key_as_the_auth_header(tmp_path, monkeypatch):
    store = ConnectionStore(tmp_path / "c.json")
    saved = install("linear", store, env={"LINEAR_API_KEY": "lin_api_SECRET123"}, interactive=False)
    entry = store.get("linear")

    assert saved["url"] == "https://mcp.linear.app/mcp" and entry["auth_prefix"] == "Bearer "
    assert store.secret("linear") == "lin_api_SECRET123" and "lin_api_SECRET123" not in (tmp_path / "c.json").read_text()
    free = install("deepwiki", store, interactive=False)
    assert free["url"].startswith("https://mcp.deepwiki.com") and store.secret("deepwiki") is None


def test_url_arguments_fill_remote_urls(tmp_path):
    store = ConnectionStore(tmp_path / "c.json")
    install("home-assistant", store, args={"url": "http://ha.local:8123/"}, env={"HA_TOKEN": "long-lived-token-1"}, interactive=False)

    assert store.get("home-assistant")["url"] == "http://ha.local:8123/api/mcp"


def test_collect_does_not_prompt_when_not_interactive():
    entry = catalog.get("exa")

    with pytest.raises(InstallError, match="EXA_API_KEY"):
        collect(entry, {}, {}, interactive=False)
    assert collect(entry, {}, {"EXA_API_KEY": "k"}, interactive=False)[1] == {"EXA_API_KEY": "k"}


# -- running installed servers: vault secrets reach the process, health, restart --------------------------


def fixture_connection(tmp_path, secret=None):
    store = ConnectionStore(tmp_path / "c.json")
    store.add("demo", "mcp", {"command": [sys.executable, SERVER], "env": {}, "env_secrets": ["RIYA_TEST_KEY"] if secret else [],
                              "autostart": True})

    if secret:
        secrets.ScopedVault("mcp.demo").set("RIYA_TEST_KEY", secret)

    return store


def test_vault_secrets_become_environment_variables_only_at_launch(tmp_path):
    store = fixture_connection(tmp_path, "vault-held-value-123")
    manager = ConnectionManager(store)

    try:
        tools = {t.name: t for t in manager.tools()}

        assert tools["mcp.demo.getenv"].execute(name="RIYA_TEST_KEY") == "vault-held-value-123"
    finally:
        manager.close()
    assert "vault-held-value-123" not in (tmp_path / "c.json").read_text()


def test_env_placeholders_in_the_command_are_filled_from_the_vault(tmp_path):
    store = ConnectionStore(tmp_path / "c.json")
    store.add("demo", "mcp", {"command": [sys.executable, SERVER, "--key={env.RIYA_TEST_KEY}"], "env_secrets": ["RIYA_TEST_KEY"]})
    secrets.ScopedVault("mcp.demo").set("RIYA_TEST_KEY", "abc-secret-123")
    manager = ConnectionManager(store)
    manager.tools()

    try:
        assert manager.clients["demo"].transport.command[-1] == "--key=abc-secret-123"
    finally:
        manager.close()


def test_dead_server_is_detected_and_restarted(tmp_path):
    manager = ConnectionManager(fixture_connection(tmp_path))
    manager.tools()

    try:
        first = manager.clients["demo"].transport._proc
        first.kill()
        first.wait()

        assert manager.health()["demo"]["alive"] is False
        assert manager.check("demo") is True
        assert manager.health()["demo"] == {"alive": True, "restarts": 1}
        assert manager.clients["demo"].transport._proc is not first
        assert manager.check("demo") is True and manager.health()["demo"]["restarts"] == 1  # healthy: no restart
    finally:
        manager.close()


def test_restart_of_unknown_or_broken_server(tmp_path):
    store = ConnectionStore(tmp_path / "c.json")
    store.add("bad", "mcp", {"command": ["definitely-not-a-real-binary-riya"]})
    manager = ConnectionManager(store)

    assert not manager.restart("ghost") and not manager.restart("bad") and "bad" in manager.errors


def test_supervisor_starts_autostart_servers_and_sweeps(tmp_path):
    from riya.daemon.supervisor import McpSupervisor

    store = fixture_connection(tmp_path)
    store.add("manual", "mcp", {"command": [sys.executable, SERVER], "autostart": False})
    manager = ConnectionManager(store)
    supervisor = McpSupervisor(manager, store)

    try:
        assert supervisor.names() == ["demo"]
        supervisor.start_all()
        assert supervisor.started == ["demo"] and "manual" not in manager.clients
        manager.clients["demo"].transport._proc.kill()
        manager.clients["demo"].transport._proc.wait()

        assert supervisor.sweep() == {"demo": True} and manager.restarts["demo"] == 1
    finally:
        manager.close()


def test_cli_catalog_and_install(monkeypatch, capsys, tmp_path):
    from riya import cli_ext

    assert cli_ext.dispatch(["riya", "connect", "mcp", "catalog", "database"]) == 0
    out = capsys.readouterr().out
    assert "postgres" in out and "sqlite" in out and "server(s)" in out

    monkeypatch.setattr("riya.mcpcat.install.shutil.which", lambda n: sys.executable if n in ("npx", "uvx") else None)
    monkeypatch.setattr("riya.connect.manager.ConnectionManager.test", lambda self, name: (True, "1 tool(s): mcp.x.y"))
    assert cli_ext.dispatch(["riya", "connect", "mcp", "install", "memory"]) == 0
    assert "Installed 'memory'" in capsys.readouterr().out and ConnectionStore().get("memory")["catalog"] == "memory"
    assert cli_ext.dispatch(["riya", "connect", "mcp", "install", "github"]) == 1
    assert "GITHUB_PERSONAL_ACCESS_TOKEN" in capsys.readouterr().out
    assert cli_ext.dispatch(["riya", "connect", "mcp", "install", "slack", "--set", "SLACK_BOT_TOKEN=xoxb-abc-12345",
                             "--set", "SLACK_TEAM_ID=T1"]) == 0
