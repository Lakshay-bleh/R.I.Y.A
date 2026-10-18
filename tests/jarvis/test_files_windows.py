import os
import shutil
import subprocess
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from functools import partial

import pytest

from riya.tools.builtin import desktop, files


# ---- files.search / recent / download ----

@pytest.fixture
def tree(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "lease-agreement.pdf").write_text("tenant pays rent monthly")
    (tmp_path / "docs" / "notes.txt").write_text("remember the Lease renewal date\nsecond line")
    (tmp_path / "photos").mkdir()
    (tmp_path / "photos" / "cat.jpg").write_text("x")
    (tmp_path / ".hidden").mkdir()
    (tmp_path / ".hidden" / "lease-secret.txt").write_text("lease")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "lease.js").write_text("lease")

    return tmp_path


def test_search_by_name_part_and_pattern_skips_hidden_and_vendor_folders(tree):
    found = files.files_search("lease", str(tree))["matches"]

    assert [os.path.basename(m["path"]) for m in found] == ["lease-agreement.pdf"]

    assert {os.path.basename(m["path"]) for m in files.files_search("*.txt", str(tree))["matches"]} == {"notes.txt"}
    assert files.files_search("nothing-like-this", str(tree))["matches"] == []


def test_search_inside_files_with_the_python_fallback(tree, monkeypatch):
    monkeypatch.setattr(files.shutil, "which", lambda name: None)
    hits = files.files_search("lease", str(tree), contents=True)["matches"]

    assert {os.path.basename(h["path"]) for h in hits} == {"notes.txt"}  # the pdf says "rent", hidden dirs skipped
    assert hits[0]["line"] == 1 and "Lease renewal" in hits[0]["text"]


@pytest.mark.skipif(not shutil.which("rg"), reason="ripgrep not installed")
def test_search_inside_files_with_ripgrep(tree):
    hits = files.files_search("renewal", str(tree), contents=True)["matches"]

    assert hits and hits[0]["path"].endswith("notes.txt") and hits[0]["line"] == 1


def test_search_limits_and_bad_roots(tree):
    for n in range(10):
        (tree / f"many{n}.log").write_text("x")

    assert len(files.files_search("many", str(tree), limit=3)["matches"]) == 3

    with pytest.raises(ValueError, match="not a folder"):
        files.files_search("x", str(tree / "nope"))


def test_recent_files_newest_first(tmp_path):
    for n, name in enumerate(["old.txt", "mid.txt", "new.txt"]):
        f = tmp_path / name
        f.write_text("x")
        os.utime(f, (1_000_000 + n * 100, 1_000_000 + n * 100))

    assert [os.path.basename(r["path"]) for r in files.files_recent(str(tmp_path), 2)] == ["new.txt", "mid.txt"]

    with pytest.raises(ValueError):
        files.files_recent(str(tmp_path / "missing"))


@pytest.fixture
def web(tmp_path):
    root = tmp_path / "www"
    root.mkdir()
    (root / "report.csv").write_text("a,b\n1,2\n")

    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    ThreadingHTTPServer.daemon_threads = True
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1"
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_download_saves_a_real_file_and_refuses_to_overwrite(web, tmp_path):
    (tmp_path / "dl").mkdir()
    result = files.files_download(web + "/report.csv?token=1", str(tmp_path / "dl"))

    assert result["saved"].endswith("dl/report.csv") and open(result["saved"]).read() == "a,b\n1,2\n"

    with pytest.raises(ValueError, match="already exists"):
        files.files_download(web + "/report.csv", str(tmp_path / "dl"))

    with pytest.raises(ValueError, match="http"):
        files.files_download("file:///etc/passwd", str(tmp_path / "x"))


def test_file_tool_risk():
    from riya.tools.safety import is_dangerous

    tools = {t.name: t for t in files.create_file_tools()}

    assert is_dangerous(tools["files.download"]) and not is_dangerous(tools["files.search"])


# ---- window management ----

class Recorder:
    def __init__(self, returncode=0):
        self.calls, self.returncode = [], returncode

    def __call__(self, args, timeout=15, stdin=None, env=None, quiet=False):
        self.calls.append({"args": list(args), "env": env})

        return subprocess.CompletedProcess(args, self.returncode, "0x1 0 h Title\n", "")


def env(monkeypatch, system, tools, returncode=0):
    rec = Recorder(returncode)
    monkeypatch.setattr(desktop, "current_os", lambda: system)
    monkeypatch.setattr(desktop, "have", lambda c: c in tools)
    monkeypatch.setattr(desktop, "run", rec)
    monkeypatch.setattr(desktop, "run_ok", lambda args, **k: rec(args, **k) and "")

    return rec


def test_window_commands_on_linux(monkeypatch):
    rec = env(monkeypatch, "linux", {"wmctrl", "xdotool"})

    desktop.window_manage("Firefox", "maximize")
    desktop.window_manage("Firefox", "restore")
    desktop.window_manage("Firefox", "fullscreen")
    desktop.window_manage("Firefox", "move_resize", x=10, y=20, width=300, height=200)
    desktop.window_manage("Firefox", "minimize")
    desktop.window_close("Firefox")

    assert [c["args"] for c in rec.calls] == [
        ["wmctrl", "-r", "Firefox", "-b", "add,maximized_vert,maximized_horz"],
        ["wmctrl", "-r", "Firefox", "-b", "remove,maximized_vert,maximized_horz"],
        ["wmctrl", "-r", "Firefox", "-b", "toggle,fullscreen"],
        ["wmctrl", "-r", "Firefox", "-e", "0,10,20,300,200"],
        ["xdotool", "search", "--name", "Firefox", "windowminimize"],
        ["wmctrl", "-c", "Firefox"],
    ]


def test_window_titles_travel_as_data_on_mac_and_windows(monkeypatch):
    evil = 'x"; do shell script "rm -rf ~'
    rec = env(monkeypatch, "mac", set())
    desktop.window_manage(evil, "minimize")
    desktop.window_close(evil)

    assert all(c["args"][-1] == evil and "rm -rf" not in " ".join(c["args"][:-1]) for c in rec.calls)

    rec = env(monkeypatch, "windows", {"powershell"})
    desktop.window_manage(evil, "maximize")

    assert rec.calls[0]["env"] == {"RIYA_TITLE": evil} and "rm -rf" not in rec.calls[0]["args"][-1]


def test_a_missing_window_is_a_clear_error_and_bad_actions_are_rejected(monkeypatch):
    env(monkeypatch, "linux", {"wmctrl"}, returncode=1)

    with pytest.raises(RuntimeError, match="No window matches"):
        desktop.window_manage("Ghost", "maximize")

    with pytest.raises(RuntimeError, match="No window matches"):
        desktop.window_close("Ghost")

    with pytest.raises(ValueError):
        desktop.window_manage("x", "explode")


def test_window_close_needs_approval_but_layout_does_not():
    from riya.tools.safety import is_dangerous

    tools = {t.name: t for t in desktop.create_desktop_tools()}

    assert is_dangerous(tools["window.close"]) and not is_dangerous(tools["window.manage"])


@pytest.mark.skipif(not (shutil.which("wmctrl") and shutil.which("xterm") and os.environ.get("DISPLAY")),
                    reason="needs an X11 display, wmctrl and xterm")
def test_window_management_on_a_real_desktop():
    if subprocess.run(["wmctrl", "-m"], capture_output=True).returncode != 0:
        pytest.skip("no window manager is running on this display")

    proc = subprocess.Popen(["xterm", "-T", "RIYA Probe", "-geometry", "40x6+60+60", "-e", "sleep", "60"])

    def geometry():
        for line in subprocess.run(["wmctrl", "-lG"], capture_output=True, text=True).stdout.splitlines():
            if "RIYA Probe" in line:
                p = line.split(None, 7)

                return tuple(int(v) for v in p[2:6])

    try:
        for _ in range(40):
            if geometry():
                break

            time.sleep(0.1)

        x, y, w, h = geometry()
        desktop.window_manage("RIYA Probe", "maximize")
        time.sleep(0.5)

        assert geometry()[2] > w * 2  # now much wider

        desktop.window_manage("RIYA Probe", "restore")
        time.sleep(0.5)
        desktop.window_manage("RIYA Probe", "move_resize", x=200, y=150, width=500, height=300)
        time.sleep(0.5)
        nx, ny, nw, nh = geometry()

        assert abs(nx - 200) < 40 and abs(nw - 500) < 40 and abs(nh - 300) < 60

        desktop.window_close("RIYA Probe")
        time.sleep(0.5)

        assert geometry() is None
    finally:
        proc.terminate()
