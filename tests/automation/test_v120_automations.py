import json
import os
import time
from datetime import datetime

import pytest

from riya.automation.engine import (
    AutomationEngine,
    AutomationError,
    AutomationStore,
    fill,
    parse_trigger,
    snapshot,
)


class Rig:
    """An engine with a fake clock and recording action callbacks."""

    def __init__(self, tmp_path, **kw):
        self.now = 1_000_000.0
        self.goals, self.tools, self.notes = [], [], []
        self.results = {}
        self.store = AutomationStore(tmp_path / "auto.json")
        self.engine = AutomationEngine(
            lambda goal, autonomous, event: self.goals.append((goal, autonomous, event)) or "goal done",
            lambda tool, args, autonomous: self.tools.append((tool, args, autonomous)) or self.results.get(tool, "ok"),
            self.store, notify=lambda t, m, speak: self.notes.append((t, m, speak)), clock=lambda: self.now, **kw)

    def advance(self, seconds):
        self.now += seconds


@pytest.fixture
def rig(tmp_path):
    return Rig(tmp_path)


def test_trigger_parsing():
    assert parse_trigger("every:15") == {"type": "every", "minutes": 15}
    assert parse_trigger("cron:*/5 * * * *")["cron"] == "*/5 * * * *"
    assert parse_trigger("file:/tmp/x::*.txt") == {"type": "file", "path": "/tmp/x", "glob": "*.txt"}
    assert parse_trigger("webhook") == {"type": "webhook"}
    assert parse_trigger("poll:github.issues_list@number")["key"] == "number"
    assert parse_trigger("site:https://example.com")["url"] == "https://example.com"

    for bad in ("sometimes", "every:abc", "every:0", "file:", "poll:", "site:ftp://x", "cron:nope"):
        with pytest.raises((AutomationError, ValueError)):
            parse_trigger(bad)


def test_store_validation_and_webhook_token(tmp_path):
    store = AutomationStore(tmp_path / "a.json")

    with pytest.raises(AutomationError):
        store.add("bad name", {"type": "webhook"}, goal="x")
    with pytest.raises(AutomationError, match="exactly one"):
        store.add("a", {"type": "webhook"})
    with pytest.raises(AutomationError, match="exactly one"):
        store.add("a", {"type": "webhook"}, goal="x", chain=[{"tool": "t"}])
    with pytest.raises(AutomationError):
        store.add("a", {"type": "webhook"}, chain=[{"nope": 1}])

    entry = store.add("hook", {"type": "webhook"}, goal="x")

    assert len(entry["token"]) >= 20 and "token" not in store.add("e", {"type": "every", "minutes": 1}, goal="x")
    assert store.remove("hook") and not store.remove("hook")


def test_every_n_minutes_fires_on_schedule(rig):
    rig.store.add("tidy", {"type": "every", "minutes": 10}, goal="clean up")

    assert rig.engine.tick() == 0
    rig.advance(601)
    assert rig.engine.tick() == 1 and rig.goals[0][0] == "clean up"
    rig.advance(300)
    assert rig.engine.tick() == 0
    rig.advance(400)
    assert rig.engine.tick() == 1


def test_cron_fires_once_per_matching_minute(rig):
    rig.now = datetime(2026, 12, 14, 9, 30, 5).timestamp()
    rig.store.add("morning", {"type": "cron", "cron": "30 9 * * *"}, goal="good morning")

    assert rig.engine.tick() == 1 and rig.engine.tick() == 0
    rig.advance(120)
    assert rig.engine.tick() == 0


def test_file_trigger_reports_created_modified_and_deleted(rig, tmp_path):
    folder = tmp_path / "watch"
    folder.mkdir()
    (folder / "old.txt").write_text("1")
    rig.store.add("w", {"type": "file", "path": str(folder), "glob": "*.txt"}, goal="process {event.file} ({event.change})")

    assert rig.engine.tick() == 0  # the first look only records what is there
    (folder / "new.txt").write_text("x")
    (folder / "ignored.log").write_text("x")
    assert rig.engine.tick() == 1 and rig.goals[-1][0] == f"process {folder / 'new.txt'} (created)"
    time.sleep(0.01)
    (folder / "old.txt").write_text("changed")
    os.utime(folder / "old.txt", (time.time() + 5, time.time() + 5))
    rig.engine.tick()
    assert rig.goals[-1][2]["change"] == "modified"
    (folder / "new.txt").unlink()
    rig.engine.tick()
    assert rig.goals[-1][2]["change"] == "deleted"


def test_file_trigger_on_a_single_file_and_missing_paths(rig, tmp_path):
    target = tmp_path / "one.txt"
    target.write_text("a")
    rig.store.add("w", {"type": "file", "path": str(target), "glob": "*"}, goal="g")
    rig.engine.tick()
    os.utime(target, (time.time() + 9, time.time() + 9))

    assert rig.engine.tick() == 1 and snapshot(str(tmp_path / "missing"), "*") == {}


def test_poll_trigger_fires_only_for_new_items(rig):
    rig.store.add("issues", {"type": "poll", "tool": "gh.issues", "key": "number", "arguments": {"repo": "a"}, "interval": 0}, goal="triage #{event.key}")
    rig.results["gh.issues"] = [{"number": 1}, {"number": 2}]

    assert rig.engine.tick() == 0  # first look: existing items are not "new"
    rig.results["gh.issues"] = [{"number": 1}, {"number": 2}, {"number": 3}]
    assert rig.engine.tick() == 1 and rig.goals[-1][0] == "triage #3"
    assert rig.engine.tick() == 0 and rig.tools[0][1] == {"repo": "a"}


def test_poll_survives_a_failing_tool_and_json_text(rig):
    rig.store.add("p", {"type": "poll", "tool": "t", "key": "id", "arguments": {}, "interval": 0}, goal="g")
    rig.results["t"] = json.dumps([{"id": 1}])
    rig.engine.tick()
    rig.results["t"] = json.dumps([{"id": 1}, {"id": 2}])

    assert rig.engine.tick() == 1

    def boom(*a):
        raise RuntimeError("down")

    rig.engine.run_tool = boom
    assert rig.engine.tick() == 0


def test_site_trigger_fires_on_outage_and_recovery_only(tmp_path):
    status = {"code": 200}
    rig = Rig(tmp_path, http_get=lambda url: status["code"])
    rig.store.add("site", {"type": "site", "url": "https://x.test", "interval": 0}, goal="site is {event.status}")

    assert rig.engine.tick() == 0
    status["code"] = 503
    assert rig.engine.tick() == 1 and rig.goals[-1][0] == "site is down"
    assert rig.engine.tick() == 0  # still down: no repeat notice
    status["code"] = 200
    assert rig.engine.tick() == 1 and rig.goals[-1][0] == "site is up"


def test_site_trigger_treats_connection_errors_as_down(tmp_path):
    def get(url):
        raise ConnectionError("refused")

    rig = Rig(tmp_path, http_get=lambda url: 200)
    rig.store.add("site", {"type": "site", "url": "https://x.test", "interval": 0}, goal="g")
    rig.engine.tick()
    rig.engine.http_get = get

    assert rig.engine.tick() == 1 and rig.goals[-1][2]["status"] == "down"


def test_chain_runs_each_step_with_templated_arguments(rig):
    rig.store.add("c", {"type": "webhook"}, chain=[{"tool": "a.b", "arguments": {"text": "got {event.payload.name}"}}, {"tool": "c.d"}])
    token = rig.store.all()["c"]["token"]
    out = rig.engine.webhook("c", token, {"name": "riya"})

    assert rig.tools == [("a.b", {"text": "got riya"}, False), ("c.d", {}, False)]
    assert "a.b: ok" in out and "c.d: ok" in out


def test_webhook_checks_the_token_and_the_trigger_type(rig):
    rig.store.add("h", {"type": "webhook"}, goal="g")
    rig.store.add("e", {"type": "every", "minutes": 1}, goal="g")
    token = rig.store.all()["h"]["token"]

    with pytest.raises(PermissionError):
        rig.engine.webhook("h", "wrong", {})
    with pytest.raises(AutomationError):
        rig.engine.webhook("e", token, {})
    with pytest.raises(AutomationError):
        rig.engine.webhook("ghost", token, {})
    assert rig.engine.webhook("h", token, {}) == "goal done"


def test_runs_are_logged_counted_and_notified(rig):
    rig.store.add("n", {"type": "webhook"}, goal="do it", speak=True)
    rig.engine.run("n")
    rig.engine.run("n")

    assert rig.store.all()["n"]["runs"] == 2
    assert [h["automation"] for h in rig.store.history()] == ["n", "n"] and rig.store.history()[0]["ok"]
    assert rig.notes[0] == ("RIYA automation: n", "goal done", True)


def test_failures_are_logged_not_raised_and_autonomy_is_passed_on(rig):
    rig.store.add("f", {"type": "webhook"}, chain=[{"tool": "boom"}], autonomous=True)

    def boom(tool, args, autonomous):
        raise RuntimeError("it broke")

    rig.engine.run_tool = boom
    assert "it broke" in rig.engine.run("f")
    assert rig.store.history()[-1]["ok"] is False
    rig.store.add("g", {"type": "webhook"}, goal="x", autonomous=True)
    rig.engine.run("g")
    assert rig.goals[-1][1] is True
    with pytest.raises(AutomationError):
        rig.engine.run("ghost")


def test_log_never_contains_secrets(rig):
    from riya.connect import secrets

    secrets.set_secret("k", "TOPSECRET-VALUE-99")
    rig.store.add("s", {"type": "webhook"}, goal="x")
    rig.results = {}
    rig.engine.run_goal = lambda *a: "result mentions TOPSECRET-VALUE-99"
    rig.engine.run("s")

    assert "TOPSECRET-VALUE-99" not in (secrets.riya_home() / "automations.log.jsonl").read_text()


def test_disabled_automations_do_not_fire(rig):
    rig.store.add("d", {"type": "every", "minutes": 1}, goal="g")
    data = rig.store.all()
    data["d"]["enabled"] = False
    rig.store.save_all(data)
    rig.advance(1000)

    assert rig.engine.tick() == 0


def test_fill_templates():
    assert fill({"a": ["{event.x.y}", "{event.none}"]}, {"x": {"y": 5}}) == {"a": ["5", ""]}


def test_cli_auto_add_list_run_log_remove(capsys, monkeypatch):
    from riya import cli_ext

    assert cli_ext.dispatch(["riya", "auto", "list"]) == 0
    assert "None yet" in capsys.readouterr().out
    assert cli_ext.dispatch(["riya", "auto", "add", "hook", "--trigger", "webhook", "--goal", "say hi"]) == 0
    assert "POST /hook/hook?token=" in capsys.readouterr().out
    assert cli_ext.dispatch(["riya", "auto", "add", "w", "--trigger", "file:/tmp::*.txt", "--chain",
                             '[{"tool":"os.battery","arguments":{}}]']) == 0
    assert cli_ext.dispatch(["riya", "auto", "add", "bad", "--trigger", "nope", "--goal", "x"]) == 2
    assert cli_ext.dispatch(["riya", "auto", "add", "bad", "--trigger", "webhook"]) == 2
    cli_ext.dispatch(["riya", "auto", "list"])
    listing = capsys.readouterr().out
    assert "hook" in listing and "chain of 1" in listing
    monkeypatch.setattr("riya.agent.runtime.run_agent", lambda *a, **k: type("R", (), {"summary": "said hi"})())
    assert cli_ext.dispatch(["riya", "auto", "run", "hook"]) == 0
    assert "said hi" in capsys.readouterr().out
    assert cli_ext.dispatch(["riya", "auto", "log"]) == 0 and "hook" in capsys.readouterr().out
    assert cli_ext.dispatch(["riya", "auto", "remove", "hook"]) == 0
    assert cli_ext.dispatch(["riya", "auto", "bogus"]) == 2


def test_saving_never_lets_a_reader_see_an_empty_store(tmp_path):
    import threading

    store = AutomationStore(tmp_path / "automations.json")
    store.save_all({"w": {"trigger": {"type": "webhook"}, "pad": "x" * 200_000}})
    stop, empty = threading.Event(), []

    def writer():
        while not stop.is_set():
            store.save_all(store.all() or {"w": {}})

    thread = threading.Thread(target=writer, daemon=True)
    thread.start()

    try:
        for _ in range(300):
            if "w" not in store.all():
                empty.append(1)
    finally:
        stop.set()
        thread.join(5)

    assert not empty
    assert [p.name for p in tmp_path.iterdir()] == ["automations.json"]
