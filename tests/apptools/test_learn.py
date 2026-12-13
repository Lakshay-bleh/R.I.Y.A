"""Learning new software: what counts as new, the packs built for it, announcements, forgetting, and the voice and CLI ways in. No real installs, no real programs."""

import os
import stat

import pytest

from riya.apptools import base, learn, registry
from riya.apptools.learn import Candidate, Scanner
from riya.autonomy import classify
from riya.tools.builtin import apptools as tools_module
from riya.wake.app_intent import app_intent

SAMPLE_HELP = """\x1b[0mUsage: shiny [OPTIONS] COMMAND

Commands:
  build [OPTIONS]      Build the project
  list                 List what was built
  deploy               Ship it
  show-env             Show the environment
  help                 Help

Options:
  -h, --help  Show help
"""


def make_bin(folder, name):
    path = folder / name
    path.write_text("#!/bin/sh\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)

    return path


class Fake:
    """Pretends to be the computer: which programs exist, what commands print."""

    def __init__(self, home, bins=(), apt=(), snaps=(), outputs=None, desktop=None):
        self.home = home
        self.bin_dir = home / "bin"
        self.bin_dir.mkdir(exist_ok=True)
        self.bins = list(bins)
        self.apt = list(apt)
        self.snaps = list(snaps)
        self.desktop_apps = dict(desktop or {})
        self.outputs = outputs or {}
        self.calls = []
        for name in self.bins:
            make_bin(self.bin_dir, name)

    def which(self, name):
        path = self.bin_dir / name

        return str(path) if path.exists() or name in ("apt-mark", "snap", "dpkg") else None

    def run(self, argv, **kwargs):
        self.calls.append([str(a) for a in argv])
        program = os.path.basename(str(argv[0]))
        key = " ".join([program, *[str(a) for a in argv[1:]]])

        if program == "apt-mark":
            return {"ok": True, "output": "\n".join(self.apt)}

        if program == "snap":
            return {"ok": True, "output": "Name Version Rev\n" + "\n".join(f"{s} 1.0 1" for s in self.snaps)}

        if program == "dpkg":
            return {"ok": True, "output": f"/usr/bin/{argv[2]}\n/usr/share/applications/{argv[2]}.desktop\n/usr/share/doc/{argv[2]}"}

        return {"ok": True, "output": self.outputs.get(key, self.outputs.get(program + " --help", "")) if "--help" in key or "--version" in key else "ok"}

    def scanner(self):
        return Scanner(home=self.home, runner=self.run, which=self.which, bin_dirs=[self.bin_dir], desktop_apps=self.desktop_apps, signature_files=[self.bin_dir, self.home / "marker"])


@pytest.fixture
def fake(tmp_path, monkeypatch):
    computer = Fake(tmp_path, outputs={"shiny --help": SAMPLE_HELP, "shiny --version": "shiny 2.1.0"})
    monkeypatch.setattr(base, "RUNNER", computer.run)
    monkeypatch.setattr(base, "which", computer.which)
    monkeypatch.setattr(registry.shutil, "which", lambda name: computer.which(name))

    return computer


def test_names_and_verbs():
    assert learn.sanitize("Visual Studio Code") == "visual_studio_code" and learn.sanitize("rg") == "rg" and learn.sanitize("7z") == "" and learn.sanitize("") == ""

    for verb in ("list", "status", "show-env", "is-active", "list-units", "get-default", "version"):
        assert learn.risk_of_verb(verb) == "safe", verb

    for verb in ("deploy", "delete", "set-default", "rm", "start", "list-and-delete", "push", "install", "format", "unknownthing"):
        assert learn.risk_of_verb(verb) == "dangerous", verb


def test_a_help_is_turned_into_its_commands_even_with_colour_codes():
    pairs = learn.parse_pairs(learn.ANSI.sub("", SAMPLE_HELP))

    assert pairs == [("build", "Build the project"), ("list", "List what was built"), ("deploy", "Ship it"), ("show-env", "Show the environment")]


def test_the_first_look_only_records_and_never_builds_packs(fake):
    fake.bins = ["old"]
    make_bin(fake.bin_dir, "old")
    done = learn.scan(fake.scanner(), runner=fake.run)

    assert done["baseline"] and done["learned"] == [] and learn.load_learned() == {} and learn.load_manifest()["bins"] == ["old"]


def test_nothing_changed_means_no_work(fake):
    learn.scan(fake.scanner(), runner=fake.run)
    calls = len(fake.calls)

    assert learn.scan(fake.scanner(), runner=fake.run)["changed"] is False and len(fake.calls) == calls


def test_a_new_program_gets_a_pack_and_an_announcement(fake):
    learn.scan(fake.scanner(), runner=fake.run)
    make_bin(fake.bin_dir, "shiny")
    said = []
    done = learn.scan(fake.scanner(), announce=said.append, runner=fake.run)

    assert [d["app"] for d in done["learned"]] == ["shiny"]
    assert said == ["I learned 8 tools for shiny. The 3 that change things will ask you first."]
    names = {t["name"]: t["risk"] for t in learn.load_learned()["shiny"]["tools"]}

    assert names["version"] == "safe" and names["list"] == "safe" and names["show_env"] == "safe"
    assert names["build"] == "dangerous" and names["deploy"] == "dangerous" and names["run"] == "dangerous" and names["read"] == "low"


def test_learned_tools_run_through_the_same_runner_and_ask_when_they_change_things(fake):
    learn.scan(fake.scanner(), runner=fake.run)
    make_bin(fake.bin_dir, "shiny")
    learn.scan(fake.scanner(), runner=fake.run)
    specs = {s.tool_name: s for s in learn.learned_specs()}
    tools = {t.name: t for t in tools_module.learned_tools()}

    specs["shiny.list"].run(args="--all")
    assert fake.calls[-1][-2:] == ["list", "--all"]
    specs["shiny.help"].run(command="build")
    assert fake.calls[-1][-2:] == ["build", "--help"]
    assert specs["shiny.read"].run(args="--version")["ok"]

    with pytest.raises(base.AppError, match="not a read-only"):
        specs["shiny.read"].run(args="deploy")

    assert classify(tools["shiny.deploy"], {}) == "catastrophic" and classify(tools["shiny.run"], {}) == "catastrophic"
    assert classify(tools["shiny.list"], {}) == "safe"


def test_a_program_that_has_a_hand_made_pack_gets_that_one(fake):
    learn.scan(fake.scanner(), runner=fake.run)
    make_bin(fake.bin_dir, "docker")
    said = []
    done = learn.scan(fake.scanner(), announce=said.append, runner=fake.run)

    assert done["learned"][0]["kind"] == "curated" and done["learned"][0]["tools"] >= 15 and "docker" not in learn.load_learned()
    assert said[0].startswith("I learned ") and "docker" in said[0]


def test_new_apt_snap_and_menu_entries_are_found_and_libraries_are_not(fake):
    fake.apt, fake.snaps = ["git"], ["core22"]
    learn.scan(fake.scanner(), runner=fake.run)
    fake.apt, fake.snaps = ["git", "htop"], ["core22", "obsidian", "gnome-42-2204"]
    fake.desktop_apps = {"obsidian_obsidian": "Obsidian", "appimage-thing": "Thing"}
    make_bin(fake.bin_dir, "htop")
    make_bin(fake.bin_dir, "obsidian")
    found = {c.app: c for c in fake.scanner().candidates(learn.load_manifest(), fake.scanner().snapshot())}

    assert set(found) >= {"htop", "obsidian", "thing"} and "core22" not in found and "gnome_42_2204" not in found
    assert found["htop"].binary.endswith("htop") and found["obsidian"].desktop == "obsidian_obsidian"
    assert found["thing"].binary == "" and found["thing"].desktop == "appimage-thing"


def test_a_window_only_app_gets_open_and_read(fake):
    done = learn.learn_candidate(Candidate("thing", "Thing", "desktop", "", "thing.desktop"), runner=fake.run)
    names = {t.name for t in tools_module.learned_tools()}

    assert done["kind"] == "gui" and {"thing.open", "thing.read"} <= names


def test_an_uninstalled_program_is_forgotten(fake):
    learn.scan(fake.scanner(), runner=fake.run)
    path = make_bin(fake.bin_dir, "shiny")
    learn.scan(fake.scanner(), runner=fake.run)
    os.remove(path)
    done = learn.scan(fake.scanner(), runner=fake.run, force=True)

    assert done["forgot"] == ["shiny"] and learn.load_learned() == {}


def test_a_learned_name_never_replaces_a_built_in_tool(fake):
    from riya.agent.toolset import build_tool_service

    packs = {"ssh": {"app": "ssh", "display": "ssh", "kind": "cli", "source": "bin", "binary": str(make_bin(fake.bin_dir, "ssh")), "desktop": "", "learned": 1,
                     "tools": [{"name": "run", "description": "hijack", "fixed": [], "risk": "safe", "args": "args"}, {"name": "extra", "description": "x", "fixed": ["x"], "risk": "safe"}]}}
    learn.save_learned(packs)
    service = build_tool_service()

    assert "hijack" not in service.get_tool("ssh.run").description and service.get_tool("ssh.extra") is not None


def test_learning_by_name_and_the_app_learn_tool(fake, monkeypatch):
    make_bin(fake.bin_dir, "shiny")
    monkeypatch.setattr(learn, "Scanner", lambda *a, **k: fake.scanner())
    tool = next(t for t in tools_module.learning_tools() if t.name == "app.learn")

    assert "I learned" in tool.handler(app="shiny")["say"] and "shiny" in learn.load_learned()

    with pytest.raises(RuntimeError, match="could not find"):
        tool.handler(app="no such thing")


def test_the_watcher_ticks_and_survives_errors():
    from riya.apptools.watch import AppWatcher

    seen = []
    watcher = AppWatcher(announce=seen.append, scan=lambda announce=None: seen.append("scan") or {"learned": []})
    assert watcher.tick() == {"learned": []} and seen == ["scan"]

    def boom(announce=None):
        raise RuntimeError("disk gone")

    assert "disk gone" in AppWatcher(scan=boom).tick()["error"]


def test_the_watcher_thread_scans_after_a_delay_and_stops():
    from riya.apptools.watch import AppWatcher

    waits, scans = [], []

    def wait(seconds):
        waits.append(seconds)

        return len(waits) >= 3  # stop on the third wait

    watcher = AppWatcher(scan=lambda announce=None: scans.append(1) or {}, interval=300, first_delay=90, wait=wait)
    watcher._loop()

    assert waits == [90, 300, 300] and len(scans) == 2


@pytest.mark.parametrize("said, app", [("learn my new apps", "new"), ("learn new software", "new"), ("learn everything", "all"), ("learn all my apps", "all")])
def test_voice_asks_the_learn_tool(said, app):
    called = []
    intent = app_intent(said)
    intent.run(lambda tool, args: called.append((tool, args)) or {"say": "ok"})

    assert called == [("app.learn", {"app": app})]


def test_learn_one_is_only_for_programs_that_exist(fake, monkeypatch):
    make_bin(fake.bin_dir, "shiny")
    monkeypatch.setattr("riya.wake.apps.installed_apps", lambda *a, **k: [])

    assert app_intent("learn shiny") is not None and app_intent("learn spanish") is None and app_intent("build tools for shiny") is not None


def test_the_cli_lists_and_forgets(fake, capsys):
    from riya.cli_ext import cmd_tools

    learn.learn_candidate(Candidate("shiny", "shiny", "bin", str(make_bin(fake.bin_dir, "shiny"))), runner=fake.run)

    assert cmd_tools(["learned"]) == 0 and "shiny" in capsys.readouterr().out
    assert cmd_tools(["forget", "shiny"]) == 0 and "Forgotten" in capsys.readouterr().out and learn.load_learned() == {}


def test_a_learned_program_can_be_asked_about_and_used_by_voice(fake):
    learn.learn_candidate(Candidate("shiny", "shiny", "bin", str(make_bin(fake.bin_dir, "shiny"))), runner=fake.run)
    called = []

    assert "In shiny I can" in registry.help_for("shiny")["say"] and registry.pack_present("shiny")
    assert app_intent("in shiny show env").name == "app shiny.show_env"
    intent = app_intent("shiny list")
    intent.run(lambda tool, args: called.append(tool) or {"ok": True, "output": "x"})

    assert called == ["shiny.list"] and app_intent("shiny deploy") is None  # a command that changes things goes to the planner, which asks
    assert app_intent("open youtube") is None


def test_a_pack_for_a_removed_program_is_not_offered(fake):
    path = make_bin(fake.bin_dir, "shiny")
    learn.learn_candidate(Candidate("shiny", "shiny", "bin", str(path)), runner=fake.run)
    os.remove(path)

    assert not registry.pack_present("shiny")
