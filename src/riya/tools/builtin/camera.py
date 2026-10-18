"""Cameras: look at the room (or whatever a webcam points at)."""

from __future__ import annotations

import base64
import re
import subprocess
from pathlib import Path

from riya.tools.builtin import desktop as D
from riya.tools.builtin.helpers import make_tool, props, s


def _v4l_name(path: Path) -> str:
    try:
        return (Path("/sys/class/video4linux") / path.name / "name").read_text().strip()
    except OSError:
        return ""


def camera_list() -> list:
    system = D.current_os()

    if system == "linux":
        return [{"device": p.name.replace("video", ""), "path": str(p), "name": _v4l_name(p)}
                for p in sorted(Path("/dev").glob("video*"), key=lambda x: int(re.sub(r"\D", "", x.name) or 0))]

    if not D.have("ffmpeg"):
        raise RuntimeError("Listing cameras needs ffmpeg.")

    if system == "mac":
        done = D.run(["ffmpeg", "-f", "avfoundation", "-list_devices", "true", "-i", ""], timeout=10)
        text = done.stderr
        video = text.split("AVFoundation audio devices")[0]

        return [{"device": m.group(1), "name": m.group(2)} for m in re.finditer(r"\[(\d+)\] (.+)", video)]

    done = D.run(["ffmpeg", "-list_devices", "true", "-f", "dshow", "-i", "dummy"], timeout=10)

    return [{"device": m.group(1), "name": m.group(1)} for m in re.finditer(r'"([^"]+)" \(video\)', done.stderr)]


def _ffmpeg_input(device: str) -> list[str]:
    system = D.current_os()

    if system == "mac":
        return ["-f", "avfoundation", "-framerate", "30", "-i", str(device)]

    if system == "windows":
        return ["-f", "dshow", "-i", f"video={device}"]

    return ["-f", "v4l2", "-i", device if str(device).startswith("/dev/") else f"/dev/video{device}"]


def _capture_cv2(device: str):
    try:
        import cv2
    except ImportError:
        return None

    cap = cv2.VideoCapture(int(device) if str(device).isdigit() else device)

    try:
        if not cap.isOpened():
            return None

        frame = None

        for _ in range(6):  # let auto-exposure settle
            ok, frame = cap.read()

        if frame is None:
            return None

        height, width = frame.shape[:2]

        if max(height, width) > 1280:
            ratio = 1280 / max(height, width)
            frame = cv2.resize(frame, (int(width * ratio), int(height * ratio)))

        ok, encoded = cv2.imencode(".png", frame)

        return encoded.tobytes() if ok else None
    finally:
        cap.release()


def _capture_ffmpeg(device: str) -> bytes:
    if not D.have("ffmpeg"):
        raise RuntimeError("Capturing from a camera needs OpenCV (pip install opencv-python) or ffmpeg.")

    done = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-y"] + _ffmpeg_input(device) +
        ["-vf", "select=gte(n\\,4),scale='min(1280,iw)':-2", "-vframes", "1", "-f", "image2pipe", "-vcodec", "png", "-"],
        capture_output=True, timeout=30,
    )

    if done.returncode != 0 or not done.stdout.startswith(b"\x89PNG"):
        raise RuntimeError((done.stderr or b"no image").decode(errors="replace").strip()[-200:])

    return done.stdout


def camera_capture(device: str = "0", question: str = "") -> dict:
    # `question` is read by the agent: a vision model uses it to focus.
    data = _capture_cv2(device) or _capture_ffmpeg(device)
    width, height = D._png_size(data)

    return {"width": width, "height": height, "device": device,
            "_image": base64.standard_b64encode(data).decode("ascii")}


def create_camera_tools() -> list:
    return [
        make_tool("camera.list", "List the cameras connected to this computer.", camera_list,
                  risk="safe", category="camera"),
        make_tool("camera.capture", "Take a picture with a camera to see the room, a whiteboard, who is at "
                  "the door. The picture is analysed by a local vision model.", camera_capture,
                  props(device=s("Camera number or path (default 0)."), question=s("What you want to know.")),
                  risk="low", category="camera", tags=("needs-consent",), capabilities=("camera",)),
    ]
