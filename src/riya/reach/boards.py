"""Boards you plug in: find them, read their serial output, flash them, and write a small program for one."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from riya.reach.store import ReachError, folder

# vendor id, product id (or None for any) -> (what it is, certain?)
USB_IDS = [
    ("303a", None, "ESP32 (built-in USB: S2, S3, C3 or C6)", True), ("2e8a", "0005", "Raspberry Pi Pico (MicroPython)", True), ("2e8a", "000a", "Raspberry Pi Pico (serial)", True),
    ("2e8a", "0003", "Raspberry Pi Pico in BOOTSEL mode (a drive, not a serial port)", True), ("2e8a", None, "Raspberry Pi Pico", True),
    ("2341", None, "Arduino", True), ("2a03", None, "Arduino", True), ("239a", None, "Adafruit board", True), ("1b4f", None, "SparkFun board", True), ("16c0", None, "Teensy", True),
    ("10c4", "ea60", "ESP32 or ESP8266 board (CP210x USB chip)", False), ("1a86", "7523", "ESP32, ESP8266 or Arduino clone (CH340 USB chip)", False), ("1a86", "55d4", "ESP32 board (CH9102 USB chip)", False),
    ("0403", "6001", "Arduino or ESP board (FTDI USB chip)", False), ("0403", "6015", "ESP or other board (FTDI USB chip)", False), ("0483", "5740", "STM32 board", True),
]
INSTALL = {"esptool": "pip install esptool", "arduino-cli": "install arduino-cli from https://arduino.github.io/arduino-cli/ (then: arduino-cli core install esp32:esp32)",
           "mpremote": "pip install mpremote", "pyserial": "pip install pyserial"}
FQBN = {"esp32": "esp32:esp32:esp32", "esp32s3": "esp32:esp32:esp32s3", "esp32c3": "esp32:esp32:esp32c3", "esp8266": "esp8266:esp8266:nodemcuv2", "uno": "arduino:avr:uno", "nano": "arduino:avr:nano",
        "mega": "arduino:avr:mega", "pico": "rp2040:rp2040:rpipico"}


def identify(vid: str, pid: str) -> tuple[str, bool]:
    vid, pid = vid.lower().zfill(4), pid.lower().zfill(4)

    for v, p, name, sure in USB_IDS:
        if v == vid and (p is None or p == pid):
            return name, sure

    return "a USB serial device", False


def family_of(text: str) -> str:
    t = text.lower()

    for key, word in (("esp32", "esp32"), ("esp8266", "esp8266"), ("pico", "pico"), ("arduino", "uno"), ("teensy", "teensy")):
        if key in t:
            return word

    return "esp32" if "esp" in t else ""



def _module_installed(name: str) -> bool:
    import importlib.util

    return importlib.util.find_spec(name) is not None


class Boards:
    def __init__(self, ports=None, runner=None, which=shutil.which, opener=None, sysroot="/sys/class/tty", system=None, has_module=None):
        self.ports = ports
        self.runner = runner or self._run
        self.which = which
        self.has_module = has_module if has_module is not None else _module_installed
        self.opener = opener
        self.sysroot = sysroot
        self.system = system or sys.platform

    @staticmethod
    def _run(cmd, timeout=180):
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace")

        return done.returncode, (done.stdout + done.stderr)

    # ------------------------------------------------------------ detect

    def _sysfs_ports(self) -> list[dict]:
        found = []
        root = Path(self.sysroot)

        if not root.exists():
            return found

        for tty in sorted(root.glob("tty[UA]*")):
            if not re.fullmatch(r"tty(USB|ACM)\d+", tty.name):
                continue

            node = (tty / "device").resolve() if (tty / "device").exists() else None
            info = {"port": f"/dev/{tty.name}", "vid": "", "pid": "", "product": "", "maker": "", "serial": ""}

            while node and node != node.parent and str(node).startswith(("/sys", str(root))):
                if (node / "idVendor").exists():
                    info["vid"] = (node / "idVendor").read_text().strip()
                    info["pid"] = (node / "idProduct").read_text().strip()
                    info["product"] = (node / "product").read_text().strip() if (node / "product").exists() else ""
                    info["maker"] = (node / "manufacturer").read_text().strip() if (node / "manufacturer").exists() else ""
                    info["serial"] = (node / "serial").read_text().strip() if (node / "serial").exists() else ""
                    break

                node = node.parent

            found.append(info)

        if self.system == "darwin":
            found += [{"port": p, "vid": "", "pid": "", "product": "", "maker": "", "serial": ""} for p in sorted(map(str, Path("/dev").glob("cu.usb*")))]

        return found

    def _listing(self) -> list[dict]:
        if self.ports is not None:
            return self.ports

        try:
            from serial.tools import list_ports  # type: ignore

            return [{"port": p.device, "vid": f"{p.vid:04x}" if p.vid is not None else "", "pid": f"{p.pid:04x}" if p.pid is not None else "", "product": p.product or "",
                     "maker": p.manufacturer or "", "serial": p.serial_number or ""} for p in list_ports.comports() if p.vid is not None or "USB" in (p.device or "")]

        except ImportError:
            return self._sysfs_ports()

    def detect(self) -> dict:
        boards = []

        for p in self._listing():
            what, sure = identify(p["vid"], p["pid"]) if p["vid"] else (family_of(p["product"]) and p["product"] or "a USB serial device", False)
            boards.append({"port": p["port"], "what": what, "sure": sure, "family": family_of(what), "usb_id": f"{p['vid']}:{p['pid']}" if p["vid"] else "", "product": p["product"], "maker": p["maker"]})

        tools = self.tools()
        missing = [name for name, path in tools.items() if not path]

        if not boards:
            text = "No board is plugged in (I see no USB serial port). Plug it in with a data cable, not a charge-only one."
        else:
            text = "; ".join(f"{b['what']} on {b['port']}" + ("" if b["sure"] else " (probably)") for b in boards) + "."

        return {"boards": boards, "count": len(boards), "tools": tools, "message": text + (f" Not installed: {', '.join(missing)}." if boards and missing else "")}

    def tools(self) -> dict:
        have = {"esptool": self.which("esptool") or self.which("esptool.py") or "", "arduino-cli": self.which("arduino-cli") or "", "mpremote": self.which("mpremote") or "", "pyserial": ""}

        if self.has_module("serial"):
            have["pyserial"] = "python module"

        if not have["esptool"] and self.has_module("esptool"):
            have["esptool"] = "python module"

        return have

    def _need(self, tool: str) -> str:
        path = self.tools().get(tool)

        if not path:
            raise ReachError(f"{tool} is not installed, so I cannot do that. To get it: {INSTALL[tool]}.")

        return path

    def _port(self, port: str = "") -> str:
        if port:
            return port

        boards = self.detect()["boards"]

        if not boards:
            raise ReachError("No board is plugged in. Plug it in with a data cable and ask again.")

        if len(boards) > 1:
            raise ReachError("More than one board is plugged in: " + ", ".join(f"{b['what']} on {b['port']}" for b in boards) + ". Say which port.")

        return boards[0]["port"]

    # ------------------------------------------------------------ serial monitor

    def read(self, port: str = "", seconds: float = 5.0, baud: int = 115200, send: str = "", max_lines: int = 60) -> dict:
        """Opens the port, optionally sends a line, and collects what the board prints for a few seconds."""

        port = self._port(port)
        seconds = max(0.5, min(float(seconds), 60.0))
        raw = self._read_raw(port, int(baud), seconds, send)
        lines = [l.rstrip() for l in raw.replace("\r", "").split("\n") if l.strip()]
        tail = lines[-max_lines:]

        return {"port": port, "lines": tail, "count": len(lines),
                "message": (f"{port} printed {len(lines)} line{'s' if len(lines) != 1 else ''}: " + " | ".join(tail[-8:])) if lines else f"{port} printed nothing in {seconds:g} seconds."}

    def _read_raw(self, port: str, baud: int, seconds: float, send: str) -> str:
        if self.opener is not None:
            conn = self.opener(port, baud)
        else:
            try:
                import serial  # type: ignore

                conn = serial.Serial(port, baud, timeout=0.2)

            except ImportError:
                conn = _PosixSerial(port, baud)

            except Exception as error:
                raise ReachError(self._open_error(port, error)) from None

        out = b""

        try:
            if send:
                conn.write((send + "\n").encode())

            end = time.time() + seconds

            while time.time() < end:
                chunk = conn.read(256)

                if chunk:
                    out += chunk

        except OSError as error:
            raise ReachError(self._open_error(port, error)) from None

        finally:
            try:
                conn.close()
            except Exception:
                pass

        return out.decode("utf-8", "replace")

    @staticmethod
    def _open_error(port: str, error) -> str:
        text = str(error)

        if "ermission" in text or "denied" in text:
            return f"I am not allowed to open {port}. On Linux add yourself to the dialout group (sudo usermod -aG dialout $USER) and sign in again."

        if "busy" in text.lower() or "Resource" in text:
            return f"{port} is in use by another program (maybe a serial monitor). Close it and try again."

        return f"I could not open {port}: {text[:120]}"

    # ------------------------------------------------------------ flash

    def flash(self, file: str, port: str = "", family: str = "", address: str = "", erase: bool = False) -> dict:
        """Writes firmware to an ESP board with esptool, or a Pico/ESP running MicroPython file with mpremote. Asks first (see the tool's risk)."""

        path = Path(file).expanduser()

        if not path.is_file():
            raise ReachError(f"I cannot find the firmware file {file}.")

        tool = self._need("esptool")
        port = self._port(port)
        base = [tool] if tool != "python module" else [sys.executable, "-m", "esptool"]
        steps = []

        if erase:
            steps.append(base + ["--port", port, "erase_flash"])

        offset = address or ("0x0" if re.search(r"merged|full|factory|esp8266", path.name.lower()) or family == "esp8266" else "0x10000")
        steps.append(base + ["--port", port, "--baud", "460800", "write_flash", offset, str(path)])
        log = ""

        for cmd in steps:
            code, out = self.runner(cmd)
            log += out

            if code != 0:
                raise ReachError(f"Flashing failed: {self._tail(out)}")

        return {"port": port, "log": self._tail(log, 6), "message": f"Wrote {path.name} to the board on {port}."}

    @staticmethod
    def _tail(text: str, n: int = 3) -> str:
        return " ".join([l.strip() for l in text.strip().splitlines() if l.strip()][-n:])[:400]

    # ------------------------------------------------------------ programs

    def projects_dir(self) -> Path:
        from riya.paths import riya_home

        path = riya_home() / "projects"
        path.mkdir(parents=True, exist_ok=True)

        return path

    def projects(self) -> dict:
        items = [p.name for p in sorted(self.projects_dir().iterdir()) if p.is_dir()]

        return {"projects": items, "message": ("Projects: " + ", ".join(items) + ".") if items else "No board projects yet."}

    @staticmethod
    def _slug(name: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "_", (name or "").lower()).strip("_")[:40]

        if not slug:
            raise ReachError("What should the project be called?")

        return slug

    def write_program(self, name: str, goal: str, board: str = "esp32", language: str = "", generate=None, **extra) -> dict:
        """Writes the code with the local model into ~/.riya/projects/<name>. Does not compile or upload anything."""

        slug = self._slug(name)
        board = (board or "esp32").lower().replace("-", "").replace(" ", "")
        language = (language or ("micropython" if board in ("pico", "picow", "micropython") else "arduino")).lower()
        lang_note = ("MicroPython code for main.py" if language == "micropython" else "an Arduino sketch in C++ (setup() and loop())")
        prompt = (f"Write {lang_note} for a {board} board. Goal: {goal}\n"
                  "Rules: print a short status line to the serial port (115200 baud) when it starts and every time it does its job, so the result can be checked. "
                  "Keep it under 80 lines. No Wi-Fi passwords or secrets in the code. Reply with ONE code block and nothing else.")
        text = (generate or self._generate)(prompt)

        if not text:
            raise ReachError("The local model is not running, so I cannot write the program. Start it (ollama serve) and ask again.")

        m = re.search(r"```[a-zA-Z+]*\n(.*?)```", text, re.S)
        code = (m.group(1) if m else text).strip() + "\n"
        directory = self.projects_dir() / slug

        if directory.exists() and any(directory.iterdir()):
            raise ReachError(f"A project called '{slug}' already exists in {directory}. Pick another name; I never overwrite your code.")

        if language == "micropython":
            directory.mkdir(parents=True)
            main = directory / "main.py"
        else:
            (directory / slug).mkdir(parents=True)
            main = directory / slug / f"{slug}.ino"

        main.write_text(code, encoding="utf-8")
        (directory / "README.txt").write_text(f"Goal: {goal}\nBoard: {board}\nLanguage: {language}\nWritten by the local model; read it before uploading.\n", encoding="utf-8")
        lines = code.count("\n")

        return {"project": slug, "path": str(directory), "file": str(main), "board": board, "language": language, "lines": lines,
                "code": code[:1500], "message": f"Wrote {lines} lines to {main}. Nothing is compiled or uploaded yet; I will ask before I do."}

    @staticmethod
    def _generate(prompt: str) -> str:
        from riya.reach.llm import ask

        return ask(prompt, "code", 900)

    def _project(self, name: str) -> tuple[Path, str]:
        directory = self.projects_dir() / self._slug(name)

        if not directory.is_dir():
            raise ReachError(f"I have no project called '{name}'. Ask me to write it first.")

        return directory, ("micropython" if (directory / "main.py").exists() else "arduino")

    def build(self, name: str, board: str = "esp32") -> dict:
        """Compiles an Arduino project with arduino-cli. Asks first."""

        directory, language = self._project(name)

        if language == "micropython":
            return {"message": "MicroPython needs no compiling; upload it directly."}

        cli = self._need("arduino-cli")
        fqbn = FQBN.get(board.lower().replace("-", ""), board)
        code, out = self.runner([cli, "compile", "--fqbn", fqbn, str(directory / directory.name)])

        if code != 0:
            raise ReachError(f"It did not compile: {self._tail(out, 6)}")

        return {"message": f"Compiled {directory.name} for {fqbn}.", "log": self._tail(out, 4)}

    def upload(self, name: str, port: str = "", board: str = "esp32", verify_seconds: float = 6.0) -> dict:
        """Puts the program on the board, then reads the serial output to check it runs. Asks first."""

        directory, language = self._project(name)
        port = self._port(port)

        if language == "micropython":
            cli = self._need("mpremote")
            code, out = self.runner([cli, "connect", port, "fs", "cp", str(directory / "main.py"), ":main.py", "+", "reset"])
        else:
            cli = self._need("arduino-cli")
            fqbn = FQBN.get(board.lower().replace("-", ""), board)
            code, out = self.runner([cli, "compile", "--upload", "-p", port, "--fqbn", fqbn, str(directory / directory.name)])

        if code != 0:
            raise ReachError(f"The upload failed: {self._tail(out, 6)}")

        time.sleep(1.0)
        seen = self.read(port, verify_seconds)

        return {"uploaded": True, "port": port, "output": seen["lines"], "message": f"Uploaded {directory.name} to {port}. " + (f"It prints: {' | '.join(seen['lines'][-5:])}" if seen["lines"] else "It printed nothing yet, so I cannot confirm it runs.")}


class _PosixSerial:
    """A bare-bones serial port for Linux and macOS when pyserial is not installed."""

    def __init__(self, port: str, baud: int):
        import termios

        speeds = {9600: termios.B9600, 19200: termios.B19200, 38400: termios.B38400, 57600: termios.B57600, 115200: termios.B115200, 230400: termios.B230400}

        if baud not in speeds:
            raise ReachError(f"Without pyserial I can only use these speeds: {', '.join(map(str, speeds))}. pip install pyserial for others.")

        try:
            self.fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)

        except OSError as error:
            raise ReachError(Boards._open_error(port, error)) from None

        attrs = termios.tcgetattr(self.fd)
        attrs[0] = 0
        attrs[1] = 0
        attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        attrs[3] = 0
        attrs[4] = attrs[5] = speeds[baud]
        termios.tcsetattr(self.fd, termios.TCSANOW, attrs)

    def read(self, n: int) -> bytes:
        import select

        ready, _, _ = select.select([self.fd], [], [], 0.2)

        return os.read(self.fd, n) if ready else b""

    def write(self, data: bytes) -> None:
        os.write(self.fd, data)

    def close(self) -> None:
        os.close(self.fd)
