import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path

import pytest
import requests

from riya.daemon import autostart
from riya.daemon.client import DaemonClient, DaemonError
from riya.daemon.scheduler import Scheduler, cron_matches
from riya.daemon.server import DaemonServer, DaemonState, info_path
from riya.osctl.base import CmdResult


class Result:
    def __init__(self, summary, success=True):
        self.summary, self.success = summary, success


def fast_runner(goal, confirm, autonomous, on_event):
    on_event("call", step=1, tool="t.x", arguments={})

    return Result(f"did {goal}")


@pytest.fixture
def daemon(tmp_path):
    def start(runner=fast_runner, confirm_timeout=5):
        state = DaemonState(runner, Scheduler(lambda *a: None, path=tmp_path / "s.json"), confirm_timeout)
        server = DaemonServer(state, token="tok123")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        started.append(server)

        return state, server, DaemonClient({"port": server.port, "token": "tok123"})

    started = []
    yield start

    for server in started:
        server.shutdown()
        server.server_close()


def test_binds_to_loopback_only(daemon):
    _, server, _ = daemon()

    assert server.server_address[0] == "127.0.0.1"


def test_requires_the_bearer_token(daemon):
    _, server, client = daemon()
    url = f"http://127.0.0.1:{server.port}/status"

    assert requests.get(url, timeout=5).status_code == 401
    assert requests.get(url, headers={"Authorization": "Bearer wrong"}, timeout=5).status_code == 401
    assert requests.get(url, headers={"Authorization": "Bearer tok123"}, timeout=5).status_code == 200


def test_rejects_foreign_host_header_dns_rebinding(daemon):
    _, server, _ = daemon()
    reply = requests.get(f"http://127.0.0.1:{server.port}/status",
                         headers={"Authorization": "Bearer tok123", "Host": "evil.example.com"}, timeout=5)

    assert reply.status_code == 401


def test_status_and_unknown_routes(daemon):
    _, _, client = daemon()

    assert client.request("GET", "/status")["version"]
    with pytest.raises(DaemonError, match="404"):
        client.request("GET", "/nope")
    with pytest.raises(DaemonError, match="400"):
        client.request("POST", "/do", {"goal": "  "})


def test_run_goal_end_to_end_streams_events_and_returns_summary(daemon):
    _, _, client = daemon()
    seen = []

    result = client.run_goal("tidy up", lambda *a: True, on_event=lambda kind, **d: seen.append(kind), poll=0.05)

    assert result.summary == "did tidy up" and result.success
    assert seen == ["call"]


def test_confirmation_round_trip_approve_and_deny(daemon):
    def runner(goal, confirm, autonomous, on_event):
        class Tool:
            name = "os.power"

        return Result("approved" if confirm(Tool(), {"action": "restart"}) else "denied")

    _, _, client = daemon(runner)
    prompts = []

    def ask(tool, arguments):
        prompts.append(tool.prompt)

        return prompts and len(prompts) == 1  # first ask -> yes

    assert client.run_goal("g", ask, poll=0.05).summary == "approved"
    assert "os.power(action='restart')" in prompts[0]
    assert client.run_goal("g", lambda *a: False, poll=0.05).summary == "denied"


def test_unanswered_confirmation_times_out_as_denied(daemon):
    def runner(goal, confirm, autonomous, on_event):
        return Result("ok" if confirm(type("T", (), {"name": "x"})(), {}) else "timed out")

    state, _, client = daemon(runner, confirm_timeout=0.3)
    job_id = client.request("POST", "/do", {"goal": "g"})["job"]
    deadline = time.time() + 5

    while time.time() < deadline and state.jobs[job_id].status == "running":
        time.sleep(0.05)

    assert state.jobs[job_id].summary == "timed out"


def test_failing_job_reports_error(daemon):
    def runner(*a):
        raise RuntimeError("boom")

    _, _, client = daemon(runner)
    result = client.run_goal("g", lambda *a: True, poll=0.05)

    assert "boom" in result.summary and result.stopped == "error"


def test_schedules_over_api(daemon):
    _, _, client = daemon()

    client.request("POST", "/schedules", {"name": "n", "goal": "g", "every_minutes": 5})
    assert client.request("GET", "/schedules")[0]["every_minutes"] == 5
    with pytest.raises(DaemonError, match="400"):
        client.request("POST", "/schedules", {"name": "bad", "goal": "g"})
    assert client.request("DELETE", "/schedules/n") == {"removed": True}


def test_stop_endpoint_sets_flag(daemon):
    state, _, client = daemon()

    client.request("POST", "/stop", {})

    assert state.stopping.wait(2)


def test_info_file_has_port_and_token_and_is_private(tmp_path):
    state = DaemonState(fast_runner, Scheduler(lambda *a: None, path=tmp_path / "s.json"))
    server = DaemonServer(state)

    try:
        server.write_info()
        data = json.loads(info_path().read_text())

        assert data["port"] == server.port and len(data["token"]) >= 32
        if os.name != "nt":
            assert (info_path().stat().st_mode & 0o777) == 0o600
        assert DaemonClient().info["token"] == data["token"]
    finally:
        server.clear_info()
        server.server_close()

    assert not info_path().exists()


def test_client_without_daemon_explains_how_to_start():
    client = DaemonClient()

    assert not client.is_running()
    with pytest.raises(DaemonError, match="riya daemon"):
        client.request("GET", "/status")


# -- scheduler ---------------------------------------------------------------------


def test_cron_matching():
    when = datetime(2026, 12, 14, 9, 30)  # a Monday

    assert cron_matches("30 9 * * *", when)
    assert cron_matches("*/15 9 * * 1", when)
    assert cron_matches("0,30 8-10 14 12 *", when)
    assert not cron_matches("31 9 * * *", when)
    assert not cron_matches("30 9 * * 0", when)
    assert cron_matches("30 9 * * 1-5", when)
    with pytest.raises(ValueError):
        cron_matches("* * *", when)


def test_sunday_is_zero_or_seven():
    sunday = datetime(2026, 12, 13, 12, 0)

    assert cron_matches("0 12 * * 0", sunday) and cron_matches("0 12 * * 7", sunday)


def test_every_n_minutes_runs_when_due_and_not_before(tmp_path):
    clock = {"now": 1_000_000.0}
    ran = []
    sched = Scheduler(lambda goal, auto, name: ran.append((goal, auto, name)), path=tmp_path / "s.json",
                      clock=lambda: clock["now"])
    sched.add("tidy", "clean downloads", every_minutes=10)

    assert sched.tick() == []
    clock["now"] += 599
    assert sched.tick() == []
    clock["now"] += 2
    assert sched.tick() == ["tidy"]
    assert ran == [("clean downloads", False, "tidy")]
    assert sched.tick() == []  # not again straight away
    clock["now"] += 601
    assert sched.tick() == ["tidy"]


def test_cron_schedule_runs_once_per_matching_minute(tmp_path):
    when = datetime(2026, 12, 14, 9, 30, 10).timestamp()
    ran = []
    sched = Scheduler(lambda *a: ran.append(a), path=tmp_path / "s.json", clock=lambda: when)
    sched.add("morning", "good morning", cron="30 9 * * *", autonomous=True)
    sched.clock = lambda: when + 600
    item = sched.load()[0]
    item["last_run"] = 0
    sched._save([item])
    sched.clock = lambda: when

    assert sched.tick() == ["morning"] and ran[0][1] is True
    assert sched.tick(when + 20) == []  # same minute: no repeat


def test_scheduler_validates_and_survives_a_failing_goal(tmp_path):
    def bad(*a):
        raise RuntimeError("x")

    sched = Scheduler(bad, path=tmp_path / "s.json", clock=lambda: 5000.0)

    with pytest.raises(ValueError):
        sched.add("a", "g")
    with pytest.raises(ValueError):
        sched.add("a", "g", every_minutes=1, cron="* * * * *")
    with pytest.raises(ValueError):
        sched.add("a", "g", cron="bad cron")
    sched.add("ok", "g", every_minutes=1)
    sched.clock = lambda: 9000.0

    assert sched.tick() == ["ok"]  # exception swallowed
    assert sched.remove("ok") and not sched.remove("ok")


def test_scheduled_jobs_cannot_confirm_dangerous_actions(daemon):
    seen = []

    def runner(goal, confirm, autonomous, on_event):
        class Tool:
            name = "os.power"

        seen.append(confirm(Tool(), {}))

        return Result("done")

    state, _, _ = daemon(runner)
    state.run_scheduled("goal", False, "n")
    deadline = time.time() + 5

    while time.time() < deadline and not seen:
        time.sleep(0.02)

    # Nobody can be asked, so the action is parked as a hold (a string id), not run.
    assert len(seen) == 1 and isinstance(seen[0], str)
    assert [h["tool"] for h in state.guard.holds("pending")] == ["os.power"]


# -- autostart -----------------------------------------------------------------------


class Runner:
    def __init__(self, ok=True):
        self.calls = []
        self.ok = ok

    def __call__(self, cmd, timeout=30, input=None):
        self.calls.append(cmd)

        return CmdResult(0 if self.ok else 1, "", "" if self.ok else "denied")


def test_autostart_linux_writes_systemd_user_unit(tmp_path):
    runner = Runner()
    message = autostart.enable("Linux", tmp_path, runner, ["/usr/bin/python", "-m", "riya", "daemon"])

    unit = (tmp_path / ".config/systemd/user/riya.service").read_text()
    assert "ExecStart=/usr/bin/python -m riya daemon" in unit and "WantedBy=default.target" in unit
    assert ["systemctl", "--user", "enable", "--now", "riya.service"] in runner.calls
    assert autostart.status("Linux", tmp_path) and "start at login" in message
    autostart.disable("Linux", tmp_path, runner)
    assert not autostart.status("Linux", tmp_path)
    assert ["systemctl", "--user", "disable", "--now", "riya.service"] in runner.calls


def test_autostart_macos_writes_launch_agent(tmp_path):
    runner = Runner()
    autostart.enable("Darwin", tmp_path, runner, ["/usr/bin/python3", "-m", "riya", "daemon"])

    plist = (tmp_path / "Library/LaunchAgents/com.riya.daemon.plist").read_text()
    assert "<string>/usr/bin/python3</string>" in plist and "<key>RunAtLoad</key><true/>" in plist
    assert ["launchctl", "load", "-w", str(tmp_path / "Library/LaunchAgents/com.riya.daemon.plist")] in runner.calls


def test_autostart_windows_uses_startup_folder_launcher(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData" / "Roaming"))
    runner = Runner()

    autostart.enable("Windows", tmp_path, runner, [r"C:\Python\python.exe", "-m", "riya", "daemon"])

    script = (tmp_path / "AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup/riya-daemon.vbs").read_text()
    assert '""C:\\Python\\python.exe""' in script and ", 0, False" in script  # hidden window
    assert runner.calls == []  # nothing else needed on Windows
    autostart.disable("Windows", tmp_path, runner)
    assert not autostart.status("Windows", tmp_path)


def test_autostart_reports_systemd_failure(tmp_path):
    with pytest.raises(Exception, match="failed"):
        autostart.enable("Linux", tmp_path, Runner(ok=False), ["x"])


def test_disable_when_never_enabled(tmp_path):
    assert "not enabled" in autostart.disable("Linux", tmp_path, Runner())


def test_daemon_command_for_source_and_frozen(monkeypatch):
    import sys

    assert autostart.daemon_command()[1:] == ["-m", "riya", "daemon"]
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert autostart.daemon_command() == [sys.executable, "daemon"]
