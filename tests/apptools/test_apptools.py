"""App packs: command lines are built right, risk is honest, generic wrappers refuse what they should, and nothing really runs."""

import json
import sqlite3
from pathlib import Path

import pytest

from riya.apptools import base, packs, registry
from riya.apptools.base import AppError
from riya.autonomy import classify
from riya.tools.builtin import apptools as tools_module
from riya.wake.app_intent import app_intent, choose, say_result


@pytest.fixture
def fake(monkeypatch):
    """Every program 'exists' and every command line is recorded instead of run."""

    calls = []

    def runner(argv, cwd=None, timeout=30, stdin=None):
        calls.append({"argv": [str(a) for a in argv], "cwd": cwd})

        return {"ok": True, "code": 0, "output": "fake output"}

    monkeypatch.setattr(base, "RUNNER", runner)
    monkeypatch.setattr(base, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(packs.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(registry.shutil, "which", lambda name: f"/usr/bin/{name}")

    return calls


def spec(name):
    return next(s for s in packs.SPECS if s.tool_name == name)


def test_command_lines_are_built_from_the_arguments(fake, tmp_path):
    spec("git.log").run(repo=str(tmp_path), count=3)
    spec("docker.ps").run(all=True)
    spec("gh.pr_list").run(repo="me/app", state="merged", limit=5)
    spec("code.open").run(path="/x/a.py", line=12)
    spec("libreoffice.convert").run(path="/docs/a.docx", to="pdf")

    argvs = [c["argv"] for c in fake]

    assert argvs[0] == ["git", "log", "-3", "--pretty=format:%h %an %ar  %s"] and fake[0]["cwd"] == str(tmp_path)
    assert argvs[1][:3] == ["docker", "ps", "-a"]
    assert argvs[2] == ["gh", "pr", "list", "--state", "merged", "--limit", "5", "--repo", "me/app"]
    assert argvs[3] == ["code", "--goto", "/x/a.py:12"]
    original = str(Path("/docs/a.docx"))

    assert argvs[4][1:4] == ["--headless", "--convert-to", "pdf"] and argvs[4][-1] == original and str(Path(original).parent) in argvs[4]


def test_a_missing_required_argument_is_asked_for_in_plain_words(fake):
    with pytest.raises(AppError, match="git.checkout needs repo"):
        spec("git.checkout").run(branch="x")

    with pytest.raises(AppError, match="docker.logs needs container"):
        spec("docker.logs").run()


def test_changes_to_a_repository_never_default_to_whichever_one_was_used_last():
    for name in ("git.add", "git.commit", "git.checkout", "git.push", "git.reset_hard", "git.stash", "git.pull", "git.clone"):
        assert spec(name).params.get("repo", (0, 0, 1))[2] is base.REQUIRED or name == "git.clone", name

    assert spec("git.status").params["repo"][2] == ""  # reads may use the last one


@pytest.mark.parametrize("name", ["git.push", "git.reset_hard", "docker.rm", "docker.rmi", "docker.prune", "docker.run", "docker.compose_down", "gh.pr_create", "gh.pr_merge", "gh.issue_create",
                                  "gh.pr_comment", "npm.install", "npm.run", "pkg.install", "code.uninstall_extension", "ollama.rm"])
def test_what_cannot_be_undone_or_leaves_the_computer_always_asks(name):
    assert spec(name).risk == "dangerous"
    assert classify(tools_module.spec_tool(spec(name)), {}) == "catastrophic"


@pytest.mark.parametrize("name", ["git.status", "git.log", "git.diff", "docker.ps", "docker.logs", "gh.pr_list", "gh.pr_view", "code.list_extensions", "pkg.search", "ollama.list", "npm.ls"])
def test_reading_is_safe(name):
    assert spec(name).risk == "safe"


def test_package_managers_pick_the_right_program_and_refuse_admin_installs(fake):
    spec("pkg.search").run(query="htop", manager="snap")
    spec("pkg.updates").run(manager="pip")
    spec("pkg.install").run(name="requests", manager="pip")

    assert [c["argv"][:2] for c in fake] == [["snap", "find"], ["pip", "list"], ["pip", "install"]]

    with pytest.raises(AppError, match="administrator"):
        spec("pkg.install").run(name="htop", manager="apt")

    with pytest.raises(AppError, match="I know"):
        spec("pkg.search").run(query="x", manager="brew")


def test_a_pack_is_offered_only_when_its_program_is_installed(monkeypatch):
    monkeypatch.setattr(base, "which", lambda name: "/usr/bin/git" if name == "git" else None)
    monkeypatch.setattr(registry.packs, "browser_dirs", lambda: [])
    names = {t.name for t in tools_module.pack_tools()}

    assert "git.status" in names and not any(n.startswith(("docker.", "gh.", "code.", "ollama.")) for n in names)


def test_cli_read_only_runs_looking_commands(fake):
    assert registry.cli_read("rg", "--version")["ok"] and registry.cli_read("docker", "ps")["ok"] and registry.cli_read("git", "status")["ok"]

    for refused in ("rm -rf /", "push origin", "list --delete", "status ; ls", "install foo", "show > out.txt"):
        with pytest.raises(AppError):
            registry.cli_read("git", refused)

    with pytest.raises(AppError, match="not a program name"):
        registry.cli_read("git; rm", "--help")


def test_cli_run_has_no_shell_and_always_asks(fake):
    with pytest.raises(AppError, match="without a shell"):
        registry.cli_run("git", "status && rm -rf x")

    registry.cli_run("git", "commit -m 'two words'")

    assert fake[-1]["argv"] == ["/usr/bin/git", "commit", "-m", "two words"]
    assert classify(tools_module.generic_tools()[3], {"app": "git"}) == "catastrophic"


def test_help_reads_the_command_list_of_any_program(fake, monkeypatch):
    sample = "Usage: tool [OPTIONS] COMMAND\n\nCommands:\n  build       Build it\n  deploy      Ship it\n  logs        Show logs\n\nOptions:\n  -h  help\n"
    monkeypatch.setattr(base, "RUNNER", lambda argv, **k: {"ok": True, "code": 0, "output": sample})

    assert registry.parse_help(sample) == ["build", "deploy", "logs"]
    assert registry.help_for("tool")["commands"] == ["build", "deploy", "logs"]
    assert "In git I can" in registry.help_for("git")["say"] and registry.help_for("vs code")["app"] == "code"


def test_the_last_used_repository_is_found(tmp_path, monkeypatch):
    for name, stamp in (("old", 1000), ("new", 2000)):
        head = tmp_path / "code" / name / ".git" / "HEAD"
        head.parent.mkdir(parents=True)
        head.write_text("x")
        import os

        os.utime(head, (stamp, stamp))

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(base.Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("RIYA_REPO", raising=False)

    assert base.default_repo() == str(tmp_path / "code" / "new")
    monkeypatch.setenv("RIYA_REPO", "/somewhere")
    assert base.default_repo() == "/somewhere"


def test_browser_bookmarks_and_history_are_read_without_the_browser(tmp_path, monkeypatch):
    profile = tmp_path / "Default"
    profile.mkdir()
    (profile / "Bookmarks").write_text(json.dumps({"roots": {"bookmark_bar": {"type": "folder", "children": [
        {"type": "url", "name": "WhatsApp Web", "url": "https://web.whatsapp.com"}, {"type": "folder", "children": [{"type": "url", "name": "Docs", "url": "https://docs.x"}]}]}}}))
    db = sqlite3.connect(profile / "History")
    db.execute("create table urls (title text, url text, last_visit_time integer)")
    db.executemany("insert into urls values (?,?,?)", [("Old", "https://a.example", 1), ("New thing", "https://b.example", 9)])
    db.commit()
    db.close()
    monkeypatch.setenv("RIYA_BROWSER_DIR", str(profile))

    assert [b["title"] for b in packs.chrome_bookmarks("whatsapp")["bookmarks"]] == ["WhatsApp Web"]
    assert packs.chrome_bookmarks("")["count"] == 2
    assert [h["url"] for h in packs.chrome_history("")["history"]] == ["https://b.example", "https://a.example"]
    assert packs.chrome_history("thing")["history"][0]["title"] == "New thing"


# -- voice ----------------------------------------------------------------------------------------------------


def test_what_can_you_do_in_an_app_is_answered_for_known_programs_only(fake, monkeypatch):
    said = app_intent("what can you do in git").run(lambda tool, args: registry.help_for(args["app"]))

    assert said.startswith("In git I can") and "status" in said
    monkeypatch.setattr(registry.shutil, "which", lambda name: None)
    monkeypatch.setattr("riya.wake.apps.installed_apps", lambda *a, **k: [])
    assert app_intent("what can you do for me in my free time") is None
    assert app_intent("what can you do with vs code") is not None


@pytest.mark.parametrize("said, tool", [("in docker show running containers", "docker.ps"), ("git status", "git.status"), ("show what changed in git", "git.status"),
                                         ("in gh list pull requests", "gh.pr_list"), ("in ollama list models", "ollama.list"), ("with ollama what is loaded", "ollama.ps")])
def test_a_clear_read_request_runs_the_matching_safe_tool(fake, said, tool):
    called = []
    intent = app_intent(said)

    assert intent is not None and intent.name == f"app {tool}"
    intent.run(lambda name, args: called.append(name) or {"ok": True, "output": "x"})
    assert called == [tool]


@pytest.mark.parametrize("said", ["in git commit", "in docker remove the container", "in chrome open youtube", "in git push", "in docker stop web", "in notepad type hello"])
def test_changes_and_unclear_requests_go_to_the_planner_not_the_fast_path(fake, said):
    assert app_intent(said) is None


def test_answers_are_short_and_say_when_it_failed():
    assert say_result("git.status", {"ok": True, "output": "## main...origin/main\n M a.py\n M b.py\n?? c.py", "folder": "/x/app"}) == "On main: 2 changed and 1 new files. In /x/app."
    assert say_result("git.status", {"ok": True, "output": "## main"}) == "On main: nothing has changed."
    assert say_result("docker.ps", {"ok": True, "output": "NAMES      IMAGE\nweb        nginx"}) == "NAMES  IMAGE; web  nginx"
    assert say_result("docker.ps", {"ok": False, "output": "Cannot connect to the Docker daemon"}).startswith("docker said: Cannot connect")
    assert say_result("chrome.bookmarks", {"ok": True, "output": "", "bookmarks": [{"title": "A", "url": "u"}]}) in ("1 found: A", "chrome answered with nothing, which usually means nothing to show.")
    assert "found" not in say_result("git.log", {"ok": True, "output": "a\nb"})
