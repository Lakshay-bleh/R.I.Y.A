"""Video and audio with ffmpeg: info, trim, merge, convert, compress, resize, extract audio, speed, mute, frames, GIF, subtitles, record the screen."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from riya.media.base import AUDIO_EXT, VIDEO_EXT, MediaError, free_name, human, note, out_path, pick, resolve, run

WHISPER_DIR = "models/whisper"


def ffmpeg_bin() -> str:
    found = shutil.which("ffmpeg")

    if found:
        return found

    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()

    except ImportError:
        raise MediaError("ffmpeg is not installed. Install it (sudo apt install ffmpeg) or pip install imageio-ffmpeg.")


def ffprobe_bin() -> str | None:
    return shutil.which("ffprobe")


def seconds(value) -> float:
    """'90', '1:30', '00:01:30.5', '1m30s' -> seconds."""

    if isinstance(value, (int, float)):
        return float(value)

    text = str(value).strip().lower()

    if re.fullmatch(r"\d+(\.\d+)?", text):
        return float(text)

    if ":" in text:
        total = 0.0

        for part in text.split(":"):
            total = total * 60 + float(part)

        return total

    m = re.fullmatch(r"(?:(\d+)\s*h)?\s*(?:(\d+)\s*m(?:in)?)?\s*(?:(\d+(?:\.\d+)?)\s*s(?:ec)?)?", text)

    if m and any(m.groups()):
        return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + float(m.group(3) or 0)

    raise MediaError(f"I don't understand the time '{value}'. Use seconds or 1:30.")


def _clock(sec: float) -> str:
    return f"{int(sec // 3600):02d}:{int(sec % 3600 // 60):02d}:{sec % 60:06.3f}"


class AV:
    def __init__(self, timeout: float = 1800):
        self.timeout = timeout

    def _ff(self, args: list[str], timeout=None) -> str:
        return run([ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y", *args], timeout or self.timeout)

    def _src(self, ref, kind="video") -> Path:
        path = pick(ref, kind)
        note(path)

        return path

    def _finish(self, src: Path, out: Path, what: str) -> dict:
        if not out.exists() or out.stat().st_size == 0:
            raise MediaError("ffmpeg produced no output.")

        note(out)

        return {"path": str(out), "used": str(src), "size": human(out.stat().st_size),
                "message": f"{what} Saved as {out.name} ({human(out.stat().st_size)}); {src.name} is untouched."}

    # ------------------------------------------------------------------ info

    def info(self, path: str = "this") -> dict:
        src = self._src(path, None)
        probe = ffprobe_bin()

        if probe:
            data = json.loads(run([probe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(src)], 60))
            streams = data.get("streams", [])
            fmt = data.get("format", {})

        else:
            raise MediaError("ffprobe is not installed (it comes with ffmpeg).")

        video = next((s for s in streams if s.get("codec_type") == "video"), None)
        audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
        duration = float(fmt.get("duration") or 0)
        result = {"path": str(src), "duration_seconds": round(duration, 2), "size": human(src.stat().st_size), "format": fmt.get("format_long_name", ""),
                  "has_video": video is not None, "has_audio": audio is not None}
        bits = [f"{src.name}: {_clock(duration)[:8]}", human(src.stat().st_size)]

        if video:
            fps = video.get("avg_frame_rate", "0/1").split("/")
            rate = round(int(fps[0]) / int(fps[1]), 2) if len(fps) == 2 and int(fps[1]) else 0
            result.update(width=video.get("width"), height=video.get("height"), video_codec=video.get("codec_name"), fps=rate)
            bits.append(f"{video.get('width')}x{video.get('height')} {video.get('codec_name')} at {rate:g} fps")

        if audio:
            result.update(audio_codec=audio.get("codec_name"), sample_rate=audio.get("sample_rate"), channels=audio.get("channels"))
            bits.append(f"audio {audio.get('codec_name')} {audio.get('sample_rate')} Hz")

        result["summary"] = ", ".join(bits) + "."

        return result

    def _has_video(self, src: Path) -> bool:
        return src.suffix.lower() in VIDEO_EXT or bool(self.info(str(src)).get("has_video"))

    # ------------------------------------------------------------------ edits

    def trim(self, path="this", start="0", end=None, duration=None, dest="") -> dict:
        src = self._src(path)
        begin = seconds(start)
        args = ["-ss", str(begin), "-i", str(src)]

        if end is not None and str(end) != "":
            length = seconds(end) - begin

            if length <= 0:
                raise MediaError("The end must be after the start.")

            args += ["-t", str(length)]

        elif duration:
            args += ["-t", str(seconds(duration))]

        out = out_path(src, "trim", dest=dest or None)
        self._ff(args + [str(out)])

        return self._finish(src, out, f"Cut from {_clock(begin)[:8]}.")

    def merge(self, paths, dest="") -> dict:
        if isinstance(paths, str):
            paths = [p.strip() for p in re.split(r",| and ", paths) if p.strip()]

        files = [self._src(p, None) for p in paths]

        if len(files) < 2:
            raise MediaError("Merging needs at least two files.")

        videos = all(self._has_video(f) for f in files)
        args = []

        for f in files:
            args += ["-i", str(f)]

        n = len(files)

        if videos:
            parts = "".join(f"[{i}:v:0]scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30[v{i}];[{i}:a:0]aresample=44100[a{i}];" for i in range(n))
            graph = parts + "".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[v][a]"
            maps = ["-map", "[v]", "-map", "[a]"]

        else:
            graph = "".join(f"[{i}:a:0]" for i in range(n)) + f"concat=n={n}:v=0:a=1[a]"
            maps = ["-map", "[a]"]

        out = out_path(files[0], "merged", dest=dest or None)

        try:
            self._ff(args + ["-filter_complex", graph, *maps, str(out)])

        except MediaError as error:
            if videos and "matches no streams" in str(error):
                raise MediaError("Every video needs a sound track to be merged; one has none.") from error

            raise

        return self._finish(files[0], out, f"Joined {n} files.")

    def convert(self, path="this", format="mp4", dest="") -> dict:
        src = self._src(path, None)
        ext = "." + format.lower().lstrip(".")
        out = out_path(src, "converted", ext, dest or None)
        args = ["-i", str(src)]

        if ext == ".mp4" and src.suffix.lower() in VIDEO_EXT:
            args += ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac"]

        elif ext == ".mp3":
            args += ["-vn", "-c:a", "libmp3lame", "-q:a", "2"]

        elif ext == ".webm":
            args += ["-c:v", "libvpx-vp9", "-crf", "35", "-b:v", "0", "-c:a", "libopus"]

        self._ff(args + [str(out)])

        return self._finish(src, out, f"Converted to {format}.")

    def compress(self, path="this", crf=28, dest="") -> dict:
        src = self._src(path)
        out = out_path(src, "small", ".mp4", dest or None)
        before = src.stat().st_size
        self._ff(["-i", str(src), "-c:v", "libx264", "-preset", "veryfast", "-crf", str(int(crf)), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", str(out)])
        result = self._finish(src, out, f"Compressed {human(before)} to {human(out.stat().st_size)}.")
        result["before"] = human(before)

        return result

    def resize(self, path="this", height=None, width=None, dest="") -> dict:
        src = self._src(path)

        if not height and not width:
            raise MediaError("Say how big: a height like 720, or a width.")

        scale = f"scale={int(width) if width else -2}:{int(height) if height else -2}"
        out = out_path(src, f"{height or width}p", ".mp4" if src.suffix.lower() in (".mp4",) else None, dest or None)
        self._ff(["-i", str(src), "-vf", scale, "-c:a", "copy", str(out)])

        return self._finish(src, out, f"Resized to {height or width}.")

    def extract_audio(self, path="this", format="mp3", dest="") -> dict:
        src = self._src(path)
        out = out_path(src, "audio", "." + format.lstrip("."), dest or None)
        codec = ["-c:a", "libmp3lame", "-q:a", "2"] if format.lstrip(".") == "mp3" else []
        self._ff(["-i", str(src), "-vn", *codec, str(out)])

        return self._finish(src, out, "Pulled out the sound.")

    def speed(self, path="this", factor=2.0, dest="") -> dict:
        src = self._src(path, None)
        f = float(factor)

        if not 0.25 <= f <= 8:
            raise MediaError("Speed must be between 0.25 and 8.")

        atempo, rest = [], f

        while rest > 2.0:
            atempo.append(2.0)
            rest /= 2.0

        while rest < 0.5:
            atempo.append(0.5)
            rest /= 0.5

        atempo.append(rest)
        chain = ",".join(f"atempo={a:g}" for a in atempo)
        out = out_path(src, f"x{f:g}", dest=dest or None)
        video = self._has_video(src)
        args = ["-i", str(src)]

        if video:
            args += ["-filter_complex", f"[0:v]setpts=PTS/{f:g}[v];[0:a]{chain}[a]", "-map", "[v]", "-map", "[a]"] if self.info(str(src)).get("has_audio") else ["-vf", f"setpts=PTS/{f:g}", "-an"]

        else:
            args += ["-filter:a", chain]

        self._ff(args + [str(out)])

        return self._finish(src, out, f"Changed the speed to {f:g}x.")

    def mute(self, path="this", dest="") -> dict:
        src = self._src(path)
        out = out_path(src, "muted", dest=dest or None)
        self._ff(["-i", str(src), "-c:v", "copy", "-an", str(out)])

        return self._finish(src, out, "Removed the sound.")

    def frames(self, path="this", every_seconds=None, count=None, dest="") -> dict:
        src = self._src(path)
        folder = free_name(resolve(dest) if dest else src.with_name(src.stem + "-frames"))
        folder.mkdir(parents=True, exist_ok=True)

        if count:
            length = float(self.info(str(src))["duration_seconds"])
            rate = f"{int(count) / max(length, 0.1):.5f}"

        else:
            rate = f"{1 / seconds(every_seconds or 1):.5f}"

        self._ff(["-i", str(src), "-vf", f"fps={rate}", str(folder / "frame-%03d.jpg")])
        files = sorted(folder.glob("frame-*.jpg"))

        if not files:
            raise MediaError("No frames came out.")

        note(folder)

        return {"folder": str(folder), "count": len(files), "message": f"Saved {len(files)} frame(s) in {folder}."}

    def gif(self, path="this", start="0", duration=3, width=480, dest="") -> dict:
        src = self._src(path)
        out = out_path(src, "clip", ".gif", dest or None)
        self._ff(["-ss", str(seconds(start)), "-t", str(seconds(duration)), "-i", str(src), "-vf",
                  f"fps=12,scale={int(width)}:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse", str(out)])

        return self._finish(src, out, "Made a GIF.")

    # ------------------------------------------------------------------ audio

    def normalise(self, path="this", dest="") -> dict:
        src = self._src(path, "audio")
        out = out_path(src, "normalised", dest=dest or None)
        self._ff(["-i", str(src), "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", str(out)])

        return self._finish(src, out, "Evened out the loudness.")

    # ------------------------------------------------------------------ subtitles

    def _model(self):
        import os

        from riya.voice.stt import load_whisper

        return load_whisper(os.environ.get("RIYA_SUBTITLE_MODEL", "small"))

    def subtitles(self, path="this", language="", burn=False, dest="") -> dict:
        """Write an .srt with faster-whisper (and, with burn=True, a copy of the video with the words on it)."""

        src = self._src(path, None)
        tmp = Path(tempfile.mkdtemp(prefix="riya-sub-"))
        wav = tmp / "audio.wav"

        try:
            self._ff(["-i", str(src), "-vn", "-ac", "1", "-ar", "16000", str(wav)])
            started = time.time()
            import wave

            import numpy as np

            with wave.open(str(wav)) as handle:
                samples = np.frombuffer(handle.readframes(handle.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0

            segments, info = self._model().transcribe(samples, language=language or None, vad_filter=True)
            cues = [(s.start, s.end, s.text.strip()) for s in segments if s.text.strip()]

        except ImportError as error:
            raise MediaError("Subtitles need faster-whisper: pip install faster-whisper") from error

        finally:
            shutil.rmtree(tmp, ignore_errors=True)

        if not cues:
            raise MediaError("I did not hear any speech in that file.")

        srt = out_path(src, "subtitles", ".srt", dest or None)
        srt.write_text("".join(f"{i}\n{_srt(a)} --> {_srt(b)}\n{t}\n\n" for i, (a, b, t) in enumerate(cues, 1)), encoding="utf-8")
        note(srt)
        result = {"path": str(srt), "used": str(src), "language": info.language, "lines": len(cues), "text": " ".join(c[2] for c in cues)[:1500],
                  "seconds": round(time.time() - started, 1), "message": f"Wrote {len(cues)} subtitle line(s) ({info.language}) to {srt.name}."}

        if burn:
            out = out_path(src, "subbed", ".mp4")
            escaped = str(srt).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
            self._ff(["-i", str(src), "-vf", f"subtitles='{escaped}'", "-c:a", "copy", str(out)])
            note(out)
            result["video"] = str(out)
            result["message"] += f" And {out.name} has them on the picture."

        return result

    # ------------------------------------------------------------------ recording

    def record_screen(self, seconds_long=5, dest="") -> dict:
        """Record the screen: GNOME's screencast service (no prompt on most setups), else ffmpeg on X11; otherwise says how to enable it."""

        length = max(1, min(int(seconds_long), 300))
        out = free_name(resolve(dest) if dest else Path.home() / "Videos" / f"riya-screen-{time.strftime('%Y%m%d-%H%M%S')}.webm")
        out.parent.mkdir(parents=True, exist_ok=True)
        reasons = []

        if sys.platform.startswith("linux"):
            gdbus = shutil.which("gdbus")

            if gdbus:
                try:
                    call = run([gdbus, "call", "--session", "--dest", "org.gnome.Shell.Screencast", "--object-path", "/org/gnome/Shell/Screencast",
                                "--method", "org.gnome.Shell.Screencast.Screencast", str(out), "{'framerate': <15>}"], 20)

                    if "true" in call:
                        time.sleep(length)
                        run([gdbus, "call", "--session", "--dest", "org.gnome.Shell.Screencast", "--object-path", "/org/gnome/Shell/Screencast",
                             "--method", "org.gnome.Shell.Screencast.StopScreencast"], 20, check=False)
                        time.sleep(1)

                        if out.exists() and out.stat().st_size:
                            note(out)

                            return {"path": str(out), "seconds": length, "method": "gnome", "size": human(out.stat().st_size), "message": f"Recorded {length} seconds of the screen to {out.name}."}

                except MediaError as error:
                    reasons.append(f"GNOME screencast: {error}")

            import os

            if os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
                try:
                    self._ff(["-f", "x11grab", "-framerate", "15", "-t", str(length), "-i", os.environ["DISPLAY"], str(out)], length + 30)

                    if out.exists() and out.stat().st_size:
                        note(out)

                        return {"path": str(out), "seconds": length, "method": "x11", "size": human(out.stat().st_size), "message": f"Recorded {length} seconds to {out.name}."}

                except MediaError as error:
                    reasons.append(f"x11grab: {error}")

        why = "; ".join(reasons) or "no screen recorder is available here"

        raise MediaError(f"I could not record the screen ({why}). On GNOME press Ctrl+Alt+Shift+R to start and stop the built-in recorder, or install wf-recorder / OBS.")


def _srt(sec: float) -> str:
    ms = int(round(sec * 1000))

    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
