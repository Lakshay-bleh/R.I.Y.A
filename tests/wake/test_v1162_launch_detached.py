"""1.16.2: things RIYA opens used to die when the daemon restarted (they ran inside its control group).
Launches now go through a transient systemd-run unit so they survive a restart."""

from riya.wake import apps


def test_spawn_uses_systemd_run_when_present():
    calls = []
    apps.spawn_detached(["gtk-launch", "firefox"], system="linux",
                        popen=lambda argv, **k: calls.append(argv), which=lambda n: "/usr/bin/systemd-run" if n == "systemd-run" else None)
    assert calls[0][:4] == ["/usr/bin/systemd-run", "--user", "--quiet", "--collect"]
    assert calls[0][-3:] == ["--", "gtk-launch", "firefox"]


def test_spawn_falls_back_without_systemd_run():
    calls = []
    apps.spawn_detached(["gtk-launch", "firefox"], system="linux",
                        popen=lambda argv, **k: calls.append((argv, k)), which=lambda n: None)
    assert calls[0][0] == ["gtk-launch", "firefox"] and calls[0][1].get("start_new_session") is True


def test_launch_goes_through_spawn_detached(monkeypatch):
    seen = []
    monkeypatch.setattr(apps, "spawn_detached", lambda argv, system=None, popen=None, which=None: seen.append(argv))
    apps.launch(apps.App("Firefox", "/x/firefox.desktop", "firefox"), system="linux", which=lambda n: "/usr/bin/gtk-launch" if n == "gtk-launch" else None)
    assert seen and seen[0][0] == "gtk-launch" and seen[0][1] == "firefox"
