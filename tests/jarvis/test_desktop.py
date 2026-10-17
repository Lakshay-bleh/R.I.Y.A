import subprocess
import sys

import pytest

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX shell")

from riya.tools.builtin import desktop
from riya.tools.builtin.desktop import is_catastrophic


class Recorder:
    """Stands in for run(): records commands, returns canned output."""

    def __init__(self, stdout="", returncode=0, stderr=""):
        self.calls = []
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr

    def __call__(self, args, timeout=15, stdin=None, env=None, quiet=False):
        self.calls.append({"args": list(args), "stdin": stdin, "env": env, "quiet": quiet})
        return subprocess.CompletedProcess(args, self.returncode, self.stdout, self.stderr)


def platform(monkeypatch, system, tools=(), stdout="", returncode=0):
    recorder = Recorder(stdout, returncode)
    monkeypatch.setattr(desktop, "current_os", lambda: system)
    monkeypatch.setattr(desktop, "have", lambda command: command in tools)
    monkeypatch.setattr(desktop, "run", recorder)

    return recorder


class FakeGui:
    def __init__(self, width=1920):
        self.calls = []
        self.width = width

    def __getattr__(self, name):
        def record(*args, **kwargs):
            self.calls.append((name, args, kwargs))

        return record

    def size(self):
        return (self.width, 1080)


@pytest.fixture
def gui(monkeypatch):
    fake = FakeGui()
    monkeypatch.setattr(desktop, "_gui", lambda: fake)

    return fake


# ---- shell safety ----

@pytest.mark.parametrize("command", [
    "rm -rf /", "rm -rf /*", "rm -rf ~", "sudo rm -fr / ", "rm -rf --no-preserve-root /",
    "mkfs.ext4 /dev/sda1", "dd if=/dev/zero of=/dev/sda", "echo hi > /dev/sda",
    ":(){ :|:& };:", "format c:", "chmod -R 777 /",
])
def test_catastrophic_commands_are_refused(command):
    assert is_catastrophic(command)

    with pytest.raises(PermissionError):
        desktop.shell_run(command)


@pytest.mark.parametrize("command", [
    "rm -rf /tmp/build", "rm file.txt", "ls -la /", "echo rm -rf", "dd if=a of=b.img", "git clean -fd",
])
def test_ordinary_commands_are_not_flagged(command):
    assert not is_catastrophic(command)


@posix_only
def test_shell_run_returns_output_and_exit_code():
    result = desktop.shell_run("echo hello && exit 3")

    assert result["stdout"].strip() == "hello" and result["returncode"] == 3


@posix_only
def test_shell_run_times_out():
    with pytest.raises(TimeoutError):
        desktop.shell_run("sleep 5", timeout=1)


@posix_only
def test_shell_output_is_clipped():
    result = desktop.shell_run("head -c 50000 /dev/zero | tr '\\0' x")

    assert len(result["stdout"]) < 9000 and "cut" in result["stdout"]


# ---- screen and input ----

def png(width, height):
    """A valid, solid-black RGB PNG."""

    import struct
    import zlib

    def chunk(kind, data):
        body = kind + data

        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    rows = (b"\x00" + b"\x00" * (width * 3)) * height

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def pillow_installed():
    try:
        import PIL  # noqa: F401

        return True
    except ImportError:
        return False


def test_screenshot_is_downscaled_and_clicks_map_back(monkeypatch, tmp_path):
    fake = FakeGui(width=400)  # a 400px-wide "screen"
    monkeypatch.setattr(desktop, "_gui", lambda: fake)
    monkeypatch.setattr(desktop, "_grab", lambda path: path.write_bytes(png(400, 200)))
    result = desktop.screen_capture(max_side=100)

    assert result["_image"]

    if pillow_installed():
        assert (result["width"], result["height"]) == (100, 50)
        assert desktop._state["scale"] == 4.0

        desktop.input_click(10, 10)
        assert fake.calls[-1][1] == (40, 40)
    else:
        # Without Pillow the image is sent as captured, so no scaling applies.
        assert result["width"] == 400 and desktop._state["scale"] == 1.0

    desktop._state["scale"] = 1.0


def test_clicks_are_scaled_from_screenshot_to_screen_space(gui):
    desktop._state["scale"] = 2.0
    desktop.input_click(100, 50, clicks=2)

    assert gui.calls[0] == ("click", (200, 100), {"button": "left", "clicks": 2})

    desktop._state["scale"] = 1.0


def test_key_combinations(gui):
    desktop.input_key("Ctrl+C")
    desktop.input_key("enter")

    assert gui.calls[0][:2] == ("hotkey", ("ctrl", "c"))
    assert gui.calls[1][:2] == ("press", ("enter",))

    with pytest.raises(ValueError):
        desktop.input_key("  ")


def test_typing_ascii_vs_unicode(monkeypatch, gui):
    pasted = []
    monkeypatch.setattr(desktop, "clipboard_set", lambda text: pasted.append(text))
    monkeypatch.setattr(desktop, "current_os", lambda: "linux")

    desktop.input_type("hello")
    desktop.input_type("héllo")

    assert gui.calls[0][0] == "write"
    assert pasted == ["héllo"] and gui.calls[1][:2] == ("hotkey", ("ctrl", "v"))


def test_missing_gui_gives_actionable_error(monkeypatch):
    import builtins

    real = builtins.__import__

    def fake_import(name, *a, **k):
        if name == "pyautogui":
            raise ImportError("no display")
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake_import)

    with pytest.raises(RuntimeError, match="pyautogui"):
        desktop.input_move(1, 1)


def test_pyautogui_calling_sys_exit_does_not_kill_the_assistant(monkeypatch):
    import builtins

    real = builtins.__import__

    def fake_import(name, *a, **k):
        if name == "pyautogui":
            raise SystemExit("You must install tkinter")
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake_import)

    with pytest.raises(RuntimeError, match="pyautogui"):
        desktop.input_move(1, 1)


# ---- clipboard ----

def test_clipboard_linux_x11_and_wayland(monkeypatch):
    rec = platform(monkeypatch, "linux", {"xclip", "wl-paste", "wl-copy"}, stdout="text")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)

    assert desktop.clipboard_get() == "text"
    assert rec.calls[-1]["args"][0] == "xclip"

    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    desktop.clipboard_set("hi")

    assert rec.calls[-1] == {"args": ["wl-copy"], "stdin": "hi", "env": None, "quiet": True}


def test_clipboard_mac_and_windows(monkeypatch):
    rec = platform(monkeypatch, "mac", stdout="x")
    desktop.clipboard_get()
    desktop.clipboard_set("hi")

    assert [c["args"] for c in rec.calls] == [["pbpaste"], ["pbcopy"]]

    rec = platform(monkeypatch, "windows", {"powershell"})
    desktop.clipboard_set("hi")

    assert "Set-Clipboard" in rec.calls[0]["args"][-1] and rec.calls[0]["stdin"] == "hi"


def test_clipboard_without_tools_explains(monkeypatch):
    platform(monkeypatch, "linux", set())

    with pytest.raises(RuntimeError, match="not supported"):
        desktop.clipboard_get()


# ---- audio / display ----

def test_volume_set_get_up_mute_on_linux(monkeypatch):
    rec = platform(monkeypatch, "linux", {"pactl"}, stdout="Volume: front-left: 30000 /  46% / -20 dB")

    assert desktop.audio_volume("get") == {"volume": 46}

    desktop.audio_volume("set", 130)
    assert rec.calls[-1]["args"] == ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "100%"]

    assert desktop.audio_volume("up") == {"volume": 56}
    assert rec.calls[-1]["args"][-1] == "56%"

    desktop.audio_volume("mute")
    assert rec.calls[-1]["args"] == ["pactl", "set-sink-mute", "@DEFAULT_SINK@", "1"]

    with pytest.raises(ValueError):
        desktop.audio_volume("set")

    with pytest.raises(ValueError):
        desktop.audio_volume("explode")


def test_volume_on_mac_uses_osascript(monkeypatch):
    rec = platform(monkeypatch, "mac", stdout="40")
    desktop.audio_volume("set", 25)

    assert rec.calls[-1]["args"] == ["osascript", "-e", "set volume output volume 25"]


def test_volume_on_windows_uses_media_keys(monkeypatch, gui):
    platform(monkeypatch, "windows")
    desktop.audio_volume("set", 40)

    assert gui.calls == [("press", ("volumedown",), {"presses": 50}), ("press", ("volumeup",), {"presses": 20})]


def test_brightness(monkeypatch):
    rec = platform(monkeypatch, "linux", {"brightnessctl"}, stdout="intel,backlight,500,50%,1000")

    assert desktop.display_brightness("get") == {"brightness": 50}
    assert desktop.display_brightness("down", 20) == {"brightness": 30}
    assert rec.calls[-1]["args"] == ["brightnessctl", "set", "30%"]

    desktop.display_brightness("set", 0)
    assert rec.calls[-1]["args"][-1] == "1%"  # never fully black


# ---- notifications, windows, media, power ----

def test_notification_arguments_are_not_interpolated_on_mac(monkeypatch):
    rec = platform(monkeypatch, "mac")
    desktop.notify_send('He said "hi"', 'a" & do shell script "rm x')
    args = rec.calls[0]["args"]

    assert args[-2:] == ['He said "hi"', 'a" & do shell script "rm x']
    assert not any("rm x" in a for a in args[:-2])


def test_notification_text_goes_through_env_on_windows(monkeypatch):
    rec = platform(monkeypatch, "windows")
    desktop.notify_send("T", "'; Remove-Item *")

    assert rec.calls[0]["env"] == {"RIYA_TITLE": "T", "RIYA_BODY": "'; Remove-Item *"}
    assert "Remove-Item" not in rec.calls[0]["args"][-1]


def test_window_list_and_focus_linux(monkeypatch):
    rec = platform(monkeypatch, "linux", {"wmctrl"}, stdout="0x01 0 host Terminal\n0x02 0 host Firefox - Docs\n")

    assert desktop.window_list() == [{"id": "0x01", "title": "Terminal"}, {"id": "0x02", "title": "Firefox - Docs"}]

    desktop.window_focus("Firefox")
    assert rec.calls[-1]["args"] == ["wmctrl", "-a", "Firefox"]


def test_focus_failure_lists_open_windows(monkeypatch):
    calls = iter([1, 0])

    def fake_run(args, **kw):
        code = next(calls)
        return subprocess.CompletedProcess(args, code, "0x01 0 host Terminal\n", "")

    monkeypatch.setattr(desktop, "current_os", lambda: "linux")
    monkeypatch.setattr(desktop, "have", lambda c: c == "wmctrl")
    monkeypatch.setattr(desktop, "run", fake_run)

    with pytest.raises(RuntimeError, match="Open windows: Terminal"):
        desktop.window_focus("Nope")


def test_window_focus_title_is_passed_as_data_on_windows(monkeypatch):
    rec = platform(monkeypatch, "windows")
    desktop.window_focus("x'); calc; ('")

    assert rec.calls[0]["env"] == {"RIYA_TITLE": "x'); calc; ('"}


def test_media_control_prefers_playerctl_then_media_keys(monkeypatch, gui):
    rec = platform(monkeypatch, "linux", {"playerctl"})
    desktop.media_control("play_pause")

    assert rec.calls[0]["args"] == ["playerctl", "play-pause"]

    platform(monkeypatch, "linux", set())
    desktop.media_control("next")

    assert gui.calls[-1][:2] == ("press", ("nexttrack",))

    with pytest.raises(ValueError):
        desktop.media_control("explode")


def test_power_commands_per_os(monkeypatch):
    rec = platform(monkeypatch, "linux", {"loginctl"})
    desktop.power_lock()
    assert rec.calls[-1]["args"] == ["loginctl", "lock-session"]

    desktop._power("shutdown")
    assert rec.calls[-1]["args"] == ["systemctl", "poweroff"]

    rec = platform(monkeypatch, "windows")
    desktop._power("restart")
    assert rec.calls[-1]["args"] == ["shutdown", "/r", "/t", "5"]


def test_failing_system_command_surfaces_its_error(monkeypatch):
    rec = platform(monkeypatch, "linux", {"pactl"}, returncode=1)
    rec.stderr = "Connection refused"

    with pytest.raises(RuntimeError, match="Connection refused"):
        desktop.audio_volume("get")


# ---- registration / risk ----

def test_tool_risk_classification():
    from riya.tools.safety import is_dangerous, risk_of

    tools = {t.name: t for t in desktop.create_desktop_tools()}

    for name in ("shell.run", "power.shutdown", "power.restart", "power.sleep"):
        assert is_dangerous(tools[name])

    for name in ("power.shutdown", "power.restart", "power.sleep"):
        assert "always-confirm" in tools[name].metadata.tags

    for name in ("screen.capture", "input.click", "input.type", "clipboard.get"):
        assert "needs-consent" in tools[name].metadata.tags

    assert risk_of(tools["time.now"]).value == "safe"
    assert not is_dangerous(tools["audio.volume"])


def test_every_desktop_tool_has_a_schema_unless_it_takes_no_arguments():
    import inspect

    for tool in desktop.create_desktop_tools():
        takes_args = bool(inspect.signature(tool.handler).parameters)

        assert bool(tool.input_schema) == takes_args, tool.name


def test_system_status_and_time_work_for_real():
    status = desktop.system_status()
    now = desktop.time_now()

    assert 0 <= status["cpu_percent"] <= 100 and status["host"]
    assert now["weekday"] and now["iso"]
