"""Turn a browser recording (webm/opus, mp4/aac, ogg, wav) into 16 kHz mono PCM."""

from __future__ import annotations

import io
import shutil
import subprocess

MAX_AUDIO_BYTES = 5 * 1024 * 1024
MAX_SECONDS = 60


class AudioError(ValueError):
    pass


def decode_with_av(data: bytes) -> bytes:
    import av

    out = bytearray()

    with av.open(io.BytesIO(data)) as container:
        stream = next((s for s in container.streams if s.type == "audio"), None)

        if stream is None:
            raise AudioError("no audio in that recording")

        resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)

        for frame in container.decode(stream):
            for piece in resampler.resample(frame):
                # planes[0] can carry alignment padding; keep exactly `samples` 16-bit values
                out += bytes(piece.planes[0])[: piece.samples * 2]

                if len(out) > MAX_SECONDS * 16000 * 2:
                    raise AudioError(f"recording is longer than {MAX_SECONDS} seconds")

        for piece in resampler.resample(None) or []:
            out += bytes(piece.planes[0])[: piece.samples * 2]

    return bytes(out)


def decode_with_ffmpeg(data: bytes, runner=subprocess.run, which=shutil.which) -> bytes:
    if not which("ffmpeg"):
        raise AudioError("cannot decode audio: install PyAV (pip install av) or ffmpeg")

    done = runner(["ffmpeg", "-v", "error", "-i", "pipe:0", "-t", str(MAX_SECONDS), "-f", "s16le", "-ar", "16000", "-ac", "1", "pipe:1"],
                  input=data, capture_output=True, timeout=60)

    if done.returncode != 0 or not done.stdout:
        raise AudioError("could not read that recording")

    return done.stdout


def to_pcm(data: bytes, decoders=None) -> bytes:
    if not data or len(data) > MAX_AUDIO_BYTES:
        raise AudioError("recording is empty or too large")

    errors = []

    for decode in decoders or (decode_with_av, decode_with_ffmpeg):
        try:
            pcm = decode(data)

            if pcm:
                return pcm

        except ImportError:
            errors.append("PyAV missing")

        except AudioError as error:
            errors.append(str(error))

        except Exception as error:
            errors.append(f"{type(error).__name__}")

    raise AudioError(errors[-1] if errors else "could not read that recording")
