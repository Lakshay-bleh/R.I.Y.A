import datetime

import pytest

from riya.jarvis.scheduler import Scheduler, SchedulerRunner, parse_duration, parse_hhmm, parse_when


class Clock:
    def __init__(self, start=None):
        self.now = start or datetime.datetime(2026, 10, 17, 12, 0).timestamp()

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def sched(tmp_path, clock):
    return Scheduler(tmp_path / "t.json", clock=clock)


def test_one_shot_runs_once_then_disappears(sched, clock):
    sched.add("stretch", in_seconds=600)

    assert sched.due() == []

    clock.now += 601
    due = sched.due()

    assert [t.goal for t in due] == ["stretch"]
    assert sched.due() == [] and sched.list() == []


def test_recurring_reschedules_from_now_not_from_the_missed_time(sched, clock):
    sched.add("check", every_seconds=3600)
    clock.now += 3 * 3600 + 5  # laptop was asleep

    assert len(sched.due()) == 1  # one catch-up firing, not three
    assert sched.list()[0].next_run == clock.now + 3600


def test_daily_picks_today_or_tomorrow(sched, clock):
    later = sched.add("a", daily_at="18:00")
    earlier = sched.add("b", daily_at="07:30")
    fmt = lambda t: datetime.datetime.fromtimestamp(t.next_run).strftime("%d %H:%M")

    assert fmt(later) == "17 18:00" and fmt(earlier) == "18 07:30"

    clock.now = later.next_run + 1
    assert [t.goal for t in sched.due()] == ["a"]
    assert fmt(sched.list()[-1]) == "18 18:00"


def test_at_in_the_past_means_tomorrow(sched):
    task = sched.add("x", at="09:00")

    assert datetime.datetime.fromtimestamp(task.next_run).day == 18


def test_persists_across_instances(sched, tmp_path, clock):
    sched.add("remember me", in_seconds=60, task_id="abc")
    again = Scheduler(tmp_path / "t.json", clock=clock)

    assert [t.id for t in again.list()] == ["abc"]


def test_cancel(sched):
    task = sched.add("x", in_seconds=60)

    assert sched.cancel(task.id) is True and sched.cancel(task.id) is False


def test_add_validation(sched):
    with pytest.raises(ValueError):
        sched.add("   ", in_seconds=5)

    with pytest.raises(ValueError):
        sched.add("x")

    with pytest.raises(ValueError):
        sched.add("x", in_seconds=5, every_seconds=100)

    with pytest.raises(ValueError, match="minute"):
        sched.add("x", every_seconds=10)


def test_adding_same_id_replaces(sched):
    sched.add("one", every_seconds=120, task_id="p")
    sched.add("two", every_seconds=120, task_id="p")

    assert [t.goal for t in sched.list()] == ["two"]


def test_corrupt_file_is_ignored(tmp_path, clock):
    (tmp_path / "t.json").write_text("garbage")

    assert Scheduler(tmp_path / "t.json", clock=clock).list() == []


def test_parsers():
    assert parse_duration("10m") == 600 and parse_duration("2h") == 7200 and parse_duration("1.5m") == 90
    assert parse_hhmm("7:05") == (7, 5)

    for bad in ("10", "m", "10x"):
        with pytest.raises(ValueError):
            parse_duration(bad)

    for bad in ("25:00", "12:60", "noon"):
        with pytest.raises(ValueError):
            parse_hhmm(bad)

    assert parse_when(["in", "5m", "call", "mum"]) == ({"in_seconds": 300}, ["call", "mum"])
    assert parse_when(["daily", "07:30", "news"])[0] == {"daily_at": "07:30"}

    with pytest.raises(ValueError):
        parse_when(["whenever", "x"])


def test_runner_hands_due_tasks_to_the_handler_and_survives_errors(sched, clock):
    import threading

    seen = []
    done = threading.Event()

    def handler(task):
        seen.append(task.goal)
        done.set()

        if task.goal == "bad":
            raise RuntimeError("boom")

    sched.add("bad", in_seconds=1)
    sched.add("good", in_seconds=1)
    clock.now += 2

    assert SchedulerRunner(sched, handler).tick() == 2
    done.wait(2)

    import time
    time.sleep(0.1)

    assert sorted(seen) == ["bad", "good"]
