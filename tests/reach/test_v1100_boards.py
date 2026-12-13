import os
import sys

import pytest

from riya.reach.boards import Boards, identify
from riya.reach.store import ReachError


def board(ports, tools=("esptool", "arduino-cli", "mpremote"), runner=None, **kw):
    return Boards(ports=ports, which=lambda n: f"/usr/bin/{n}" if n in tools else None, has_module=lambda m: (m == "esptool" and "esptool" in tools) or (m == "serial" and "pyserial" in tools), runner=runner, **kw)


ESP = [{"port": "/dev/ttyUSB0", "vid": "10c4", "pid": "ea60", "product": "CP2102", "maker": "Silicon Labs", "serial": "0001"}]


@pytest.mark.parametrize("vid,pid,word", [("303a", "1001", "ESP32"), ("2e8a", "0005", "Pico"), ("2341", "0043", "Arduino"), ("1a86", "7523", "CH340"), ("dead", "beef", "USB serial")])
def test_usb_ids_become_boards(vid, pid, word):
    assert word in identify(vid, pid)[0]


def test_detect_nothing_says_so():
    out = board([]).detect()

    assert out["count"] == 0 and "No board is plugged in" in out["message"]


def test_detect_names_the_board_and_what_is_missing():
    out = board(ESP, tools=("mpremote",)).detect()

    assert out["boards"][0]["family"] == "esp32" and "probably" in out["message"] and "esptool" in out["message"]


def test_reading_the_serial_monitor():
    class Conn:
        def __init__(self): self.sent, self.data = [], [b"boot ok\r\nLED on\r\n", b"LED off\r\n"]
        def write(self, b): self.sent.append(b)
        def read(self, n): return self.data.pop(0) if self.data else b""
        def close(self): pass

    conn = Conn()
    out = board(ESP, opener=lambda p, b: conn).read(seconds=0.6, send="hello")

    assert out["lines"] == ["boot ok", "LED on", "LED off"] and conn.sent == [b"hello\n"] and "LED off" in out["message"]


def test_reading_with_no_board_is_plain():
    with pytest.raises(ReachError, match="No board is plugged in"):
        board([]).read()


def test_two_boards_must_be_told_apart():
    two = ESP + [{"port": "/dev/ttyACM0", "vid": "2341", "pid": "0043", "product": "", "maker": "", "serial": ""}]

    with pytest.raises(ReachError, match="Say which port"):
        board(two).read()


@pytest.mark.skipif(sys.platform == "win32", reason="termios")
def test_posix_serial_without_pyserial():
    import pty

    from riya.reach.boards import _PosixSerial

    master, slave = pty.openpty()
    os.write(master, b"hello from board\n")
    conn = _PosixSerial(os.ttyname(slave), 115200)

    try:
        got = b""

        for _ in range(5):
            got += conn.read(64)

        assert b"hello from board" in got
    finally:
        conn.close()
        os.close(master)
        os.close(slave)


def test_flash_runs_esptool_and_missing_tool_is_explained(tmp_path):
    fw = tmp_path / "app.bin"
    fw.write_bytes(b"x")
    ran = []
    b = board(ESP, runner=lambda cmd, timeout=180: (ran.append(cmd) or (0, "Hash of data verified.")))
    out = b.flash(str(fw))

    assert ran[0][1:5] == ["--port", "/dev/ttyUSB0", "--baud", "460800"] and "write_flash" in ran[0] and "0x10000" in ran[0] and "Wrote app.bin" in out["message"]

    with pytest.raises(ReachError, match="pip install esptool"):
        board(ESP, tools=()).flash(str(fw))

    with pytest.raises(ReachError, match="Flashing failed: A fatal error"):
        board(ESP, runner=lambda cmd, timeout=180: (2, "A fatal error occurred: Failed to connect")).flash(str(fw))


def test_write_program_goes_to_projects_and_never_overwrites(home):
    b = board(ESP)
    gen = lambda prompt: "Here:\n```cpp\nvoid setup(){Serial.begin(115200);}\nvoid loop(){Serial.println(\"blink\");delay(500);}\n```"
    out = b.write_program("Blink LED", "blink the led", "esp32", generate=gen)

    assert out["file"].replace("\\", "/").endswith("projects/blink_led/blink_led/blink_led.ino") and "Serial.println" in open(out["file"]).read() and "Nothing is compiled" in out["message"]

    with pytest.raises(ReachError, match="never overwrite"):
        b.write_program("blink led", "again", generate=gen)

    py = b.write_program("pico led", "blink", "pico", generate=lambda p: "```python\nprint('hi')\n```")

    assert py["file"].endswith("main.py") and py["language"] == "micropython"


def test_no_local_model_is_explained(home):
    with pytest.raises(ReachError, match="local model is not running"):
        board(ESP).write_program("x", "y", generate=lambda p: "")


def test_build_and_upload_then_read_serial(home):
    calls = []
    conn = type("C", (), {"write": lambda s, b: None, "read": lambda s, n: b"blink\n", "close": lambda s: None})()
    b = board(ESP, runner=lambda cmd, timeout=180: (calls.append(cmd) or (0, "ok")), opener=lambda p, br: conn)
    b.write_program("blink", "blink", "esp32", generate=lambda p: "```\nvoid setup(){}\nvoid loop(){}\n```")
    b.build("blink")
    out = b.upload("blink", verify_seconds=0.5)

    assert "esp32:esp32:esp32" in calls[0] and "--upload" in calls[1] and "blink" in out["message"] and out["output"]
