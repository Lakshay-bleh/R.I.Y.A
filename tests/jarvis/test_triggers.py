from types import SimpleNamespace as NS

import pytest

from riya.jarvis.assistant import Jarvis
from riya.jarvis.brain import ScriptedBrain, Step
from riya.jarvis.settings import JarvisSettings
from riya.jarvis.triggers import KINDS, Context, Watcher, WatcherRunner, WatcherStore, evaluate


class FakePsutil:
    def __init__(self):
        self.battery = NS(percent=80, power_plugged=False)
        self.cpu = 5.0
        self.mem = 40.0
        self.disk = 30.0
        self.procs = []

    def sensors_battery(self):
        return self.battery

    def cpu_percent(self, interval=None):
        return self.cpu

    def virtual_memory(self):
        return NS(percent=self.mem)

    def disk_usage(self, path):
        return NS(percent=self.disk)

    def process_iter(self, attrs):
        return [NS(info={"name": n}) for n in self.procs]


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def world():
    ps, clock = FakePsutil(), Clock()
    ctx = Context.__new__(Context)
    ctx.psutil, ctx.ha, ctx.now = ps, None, clock
    ctx.up = {"nas.local": True}
    ctx.ping = lambda host: ctx.up[host]

    return ps, clock, ctx


def watcher(kind, **params):
    return Watcher("w1", "t", kind, "do it", params)


def check(w, ctx, state):
    return evaluate(w, state, ctx)


# ---- conditions ----

def test_battery_below_fires_once_when_it_drops_and_not_while_charging(world):
    ps, _, ctx = world
    w, state = watcher("battery_below", percent=20), {}

    assert check(w, ctx, state) is None

    ps.battery = NS(percent=15, power_plugged=False)
    assert "15%" in check(w, ctx, state)
    assert check(w, ctx, state) is None  # still low: no repeat

    ps.battery = NS(percent=14, power_plugged=True)  # plugged in: condition ends
    assert check(w, ctx, state) is None

    ps.battery = NS(percent=10, power_plugged=False)
    assert check(w, ctx, state)  # a new drop fires again


def test_battery_above_and_machines_without_a_battery(world):
    ps, _, ctx = world
    ps.battery = NS(percent=95, power_plugged=True)

    assert check(watcher("battery_above", percent=90), ctx, {})

    ps.battery = None  # a desktop PC
    assert check(watcher("battery_below", percent=20), ctx, {}) is None


def test_cpu_must_stay_high_for_the_whole_duration(world):
    ps, clock, ctx = world
    w, state = watcher("cpu_above", percent=90, minutes=2), {}
    ps.cpu = 95

    assert check(w, ctx, state) is None
    clock.now += 60
    assert check(w, ctx, state) is None

    ps.cpu = 10  # a dip resets the clock
    assert check(w, ctx, state) is None
    ps.cpu = 95
    clock.now += 30
    assert check(w, ctx, state) is None
    clock.now += 125

    assert "above 90%" in check(w, ctx, state)
    assert check(w, ctx, state) is None  # once


def test_memory_and_disk(world):
    ps, _, ctx = world
    ps.mem, ps.disk = 93, 97

    assert "93%" in check(watcher("memory_above", percent=90), ctx, {})
    assert "97%" in check(watcher("disk_above", percent=95), ctx, {})
    assert check(watcher("disk_above", percent=99), ctx, {}) is None


def test_file_appears_ignores_existing_files_and_matches_patterns(world, tmp_path):
    _, _, ctx = world
    (tmp_path / "old.pdf").write_text("x")
    w, state = watcher("file_appears", directory=str(tmp_path), pattern="*.pdf"), {}

    assert check(w, ctx, state) is None  # the baseline: nothing fires for what is already there

    (tmp_path / "invoice.pdf").write_text("x")
    (tmp_path / "photo.jpg").write_text("x")

    detail = check(w, ctx, state)

    assert "invoice.pdf" in detail and "photo.jpg" not in detail
    assert check(w, ctx, state) is None

    (tmp_path / "second.pdf").write_text("x")

    assert "second.pdf" in check(w, ctx, state)
    assert check(watcher("file_appears", directory=str(tmp_path / "missing")), ctx, {}) is None


def test_process_started_and_stopped(world):
    ps, _, ctx = world
    started, stopped = watcher("process_started", process="steam"), watcher("process_stopped", process="backup")
    s1, s2 = {}, {}
    ps.procs = ["backupd"]

    assert check(started, ctx, s1) is None and check(stopped, ctx, s2) is None

    ps.procs = ["Steam", "bash"]

    assert "started" in check(started, ctx, s1)
    assert "stopped" in check(stopped, ctx, s2)


def test_host_down_and_up_poll_at_most_every_thirty_seconds(world):
    _, clock, ctx = world
    down, state = watcher("host_down", host="nas.local"), {}

    assert check(down, ctx, state) is None

    ctx.up["nas.local"] = False
    clock.now += 10
    assert check(down, ctx, state) is None  # too soon to look again

    clock.now += 25
    assert "not answering" in check(down, ctx, state)


def test_home_state_watches_a_smart_home_entity(world):
    _, _, ctx = world
    ctx.ha = NS(state=lambda entity: {"state": "on"})
    w, state = watcher("home_state", entity="light.hall", state="on"), {}

    assert "light.hall is now on" in check(w, ctx, state) and check(w, ctx, state) is None

    ctx.ha = None
    assert check(watcher("home_state", entity="x", state="on"), ctx, {}) is None  # no Home Assistant: quiet


# ---- store ----

def test_store_validates_persists_and_removes(tmp_path):
    store = WatcherStore(tmp_path / "w.json")
    w = store.add("low battery", "battery_below", "Tell me", {"percent": 15, "minutes": None, "path": ""}, cooldown_minutes=30)

    assert w.params == {"percent": 15} and w.cooldown_s == 1800
    assert [x.id for x in WatcherStore(tmp_path / "w.json").items] == [w.id]  # survives a restart

    for kind, params, match in (("moon_phase", {}, "kind must be"), ("battery_below", {}, "needs: percent"),
                                ("cpu_above", {"percent": 90}, "needs: minutes"), ("file_appears", {"directory": ""}, "needs: directory")):
        with pytest.raises(ValueError, match=match):
            store.add("x", kind, "go", params)

    with pytest.raises(ValueError, match="goal"):
        store.add("x", "battery_below", "  ", {"percent": 5})

    assert store.remove(w.id) is True and store.remove(w.id) is False
    assert WatcherStore(tmp_path / "w.json").items == []


def test_every_kind_documents_its_parameters():
    assert set(KINDS) >= {"battery_below", "file_appears", "process_started", "host_down", "home_state"}
    assert all(params and desc for params, desc in KINDS.values())


# ---- runner ----

def test_runner_fires_the_handler_and_respects_the_cooldown(world, tmp_path):
    import threading

    ps, clock, ctx = world
    store = WatcherStore(tmp_path / "w.json")
    store.add("mem", "memory_above", "Free some memory", {"percent": 90}, cooldown_minutes=5)
    fired, seen = threading.Event(), []

    def handler(w, detail):
        seen.append((w.goal, detail))
        fired.set()

    runner = WatcherRunner(store, handler, ctx, clock=clock)
    ps.mem = 95

    assert runner.tick() == 1
    fired.wait(2)
    assert seen == [("Free some memory", "memory is 95% full")]

    ps.mem = 50
    runner.tick()
    ps.mem = 96
    clock.now += 60
    assert runner.tick() == 0  # fresh edge, but still inside the cooldown

    ps.mem = 50
    runner.tick()
    ps.mem = 97
    clock.now += 600
    assert runner.tick() == 1


def test_a_crashing_condition_or_handler_never_stops_the_others(world, tmp_path):
    import threading

    ps, clock, ctx = world
    store = WatcherStore(tmp_path / "w.json")
    store.add("bad", "disk_above", "x", {"percent": 10})
    store.add("good", "memory_above", "y", {"percent": 10})
    ps.disk_usage = lambda path: (_ for _ in ()).throw(OSError("unreadable"))
    done = threading.Event()

    def handler(w, detail):
        done.set()
        raise RuntimeError("handler exploded")

    runner = WatcherRunner(store, handler, ctx, clock=clock)

    assert runner.tick() == 1
    assert done.wait(2)
    runner.start()
    runner.stop()


# ---- through the assistant ----

class Speaker:
    def available(self):
        return False

    def speak(self, text):
        pass


def make(steps):
    out = []
    jarvis = Jarvis(JarvisSettings(), brain=ScriptedBrain(steps), speaker=Speaker(), out=out.append)

    return jarvis, out


def test_the_agent_can_set_up_list_and_remove_watchers():
    from riya.jarvis.brain import ToolCall

    jarvis, _ = make([
        Step(tool_calls=[ToolCall("1", "watch.add", {"name": "downloads", "kind": "file_appears",
                                                      "goal": "Tell me what arrived", "directory": "/tmp"})], stop="tool_use"),
        Step(text="I'll keep an eye on it."),
    ])
    result = jarvis.new_agent().run("let me know when something lands in /tmp")

    assert result.answer == "I'll keep an eye on it." and len(jarvis.watchers.items) == 1
    assert "downloads" in jarvis.watchers.items[0].describe()


def test_a_fired_watcher_runs_unattended_and_reports(tmp_path):
    jarvis, out = make([Step(text="Your battery is low; plug in.")])
    w = jarvis.watchers.add("battery", "battery_below", "Warn me", {"percent": 20})
    jarvis.run_watch(w, "battery is at 12%")

    assert out == ["Your battery is low; plug in."]
    assert "battery is at 12%" in jarvis.brain.calls[0]["messages"][0]["content"]  # the model is told why it was woken


def test_a_watcher_that_finds_nothing_to_do_stays_silent():
    jarvis, out = make([Step(text="NOTHING")])
    jarvis.run_watch(jarvis.watchers.add("x", "memory_above", "check", {"percent": 1}), "memory is 99%")

    assert out == []


def test_watcher_runs_cannot_approve_dangerous_actions():
    from riya.jarvis.brain import ToolCall

    jarvis, out = make([
        Step(tool_calls=[ToolCall("1", "shell.run", {"command": "echo hi"})], stop="tool_use"),
        Step(text="I could not run that."),
    ])
    jarvis.run_watch(jarvis.watchers.add("x", "memory_above", "clean up", {"percent": 1}), "memory is 99%")

    assert not any(e.get("tool") == "shell.run" and e.get("success") for e in jarvis.audit.tail())
