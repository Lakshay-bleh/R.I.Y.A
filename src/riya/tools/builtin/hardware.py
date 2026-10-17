"""Physical hardware: Wake-on-LAN and serial devices (Arduino, ESP32, ...)."""

from __future__ import annotations

import re
import socket
import time

from riya.tools.builtin.helpers import i, make_tool, props, s


def magic_packet(mac: str) -> bytes:
    digits = re.sub(r"[^0-9a-fA-F]", "", mac)

    if len(digits) != 12:
        raise ValueError(f"'{mac}' is not a valid MAC address")

    return b"\xff" * 6 + bytes.fromhex(digits) * 16


def wake_on_lan(mac: str, broadcast: str = "255.255.255.255") -> dict:
    packet = magic_packet(mac)

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.sendto(packet, (broadcast, 9))

    return {"sent_to": mac}


def _serial():
    try:
        import serial
        import serial.tools.list_ports  # noqa: F401
    except ImportError:
        raise RuntimeError("Serial devices need pyserial: pip install pyserial")

    return serial


def serial_ports() -> list:
    return [
        {"port": p.device, "description": p.description}
        for p in _serial().tools.list_ports.comports()
    ]


def serial_send(port: str, data: str, baud: int = 9600, read_lines: int = 1,
                timeout: float = 2) -> dict:
    """Write a line and read back the reply lines."""

    serial = _serial()
    replies = []

    with serial.Serial(port, int(baud), timeout=float(timeout)) as device:
        # Boards like the Arduino reset when the port opens.
        time.sleep(0.1)
        device.write((data + "\n").encode("utf-8"))
        device.flush()

        for _ in range(int(read_lines)):
            line = device.readline().decode("utf-8", errors="replace").strip()

            if not line:
                break

            replies.append(line)

    return {"sent": data, "replies": replies}


def create_hardware_tools() -> list:
    return [
        make_tool(
            "hardware.wake_on_lan", "Wake a computer on the local network by MAC address.",
            wake_on_lan,
            props(["mac"], mac=s("MAC address, e.g. AA:BB:CC:DD:EE:FF."),
                  broadcast=s("Broadcast address (default 255.255.255.255).")),
            category="hardware", capabilities=("network",),
        ),
        make_tool(
            "hardware.serial_ports", "List connected serial devices (Arduino, ESP32, ...).",
            serial_ports, risk="safe", category="hardware",
        ),
        make_tool(
            "hardware.serial_send",
            "Send a line to a serial device and read its reply. Controls real hardware.",
            serial_send,
            props(["port", "data"], port=s("Port, e.g. /dev/ttyUSB0 or COM3."),
                  data=s("Line to send."), baud=i("Baud rate (default 9600)."),
                  read_lines=i("Reply lines to read (default 1)."),
                  timeout=i("Seconds to wait per line (default 2).")),
            risk="dangerous", category="hardware", capabilities=("hardware",),
        ),
    ]
