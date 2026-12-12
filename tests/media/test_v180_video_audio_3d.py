"""1.8 VIDEO/AUDIO (ffmpeg) and 3D (trimesh)."""

import shutil
import subprocess
import wave

import pytest

from riya.media.av import AV, _srt, seconds
from riya.media.base import MediaError

needs_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg is not installed")


def test_time_words_and_srt_format():
    assert seconds("90") == 90 and seconds("1:30") == 90 and seconds("00:01:30.5") == 90.5 and seconds("1m30s") == 90 and seconds("5s") == 5

    with pytest.raises(MediaError):
        seconds("soon")

    assert _srt(3661.5) == "01:01:01,500"


@pytest.fixture
def clip(tmp_path):
    tone = tmp_path / "tone.wav"

    with wave.open(str(tone), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x10\x20" * 16000 * 4)

    path = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=4:size=320x180:rate=15", "-i", str(tone),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)

    return path


@needs_ffmpeg
def test_video_tools(clip, tmp_path):
    av = AV()
    info = av.info(str(clip))

    assert info["has_video"] and info["has_audio"] and info["width"] == 320 and 3.5 < info["duration_seconds"] < 4.5

    trimmed = av.trim(str(clip), "1", "3")

    assert 1.5 < av.info(trimmed["path"])["duration_seconds"] < 2.5 and "untouched" in trimmed["message"]
    assert av.info(av.speed(str(clip), 2)["path"])["duration_seconds"] < 2.5
    assert av.info(av.resize(str(clip), height=90)["path"])["height"] == 90
    assert av.info(av.convert(str(clip), "webm")["path"])["video_codec"] == "vp9"
    assert not av.info(av.mute(str(clip))["path"])["has_audio"]
    audio = av.extract_audio(str(clip))

    assert audio["path"].endswith(".mp3") and not av.info(audio["path"])["has_video"]
    assert av.compress(str(clip))["path"].endswith("clip-small.mp4")
    assert av.gif(str(clip), "0", 1)["path"].endswith(".gif")
    assert av.frames(str(clip), count=3)["count"] in (2, 3, 4)
    merged = av.merge([str(clip), str(clip)])

    assert 7 < av.info(merged["path"])["duration_seconds"] < 9
    assert av.normalise(audio["path"])["path"].endswith(".mp3")
    assert clip.exists()


@needs_ffmpeg
def test_missing_file_and_bad_trim_are_said_plainly(clip):
    with pytest.raises(MediaError):
        AV().trim(str(clip), "3", "1")

    with pytest.raises(MediaError, match="find"):
        AV().info(str(clip.parent / "nope.mp4"))


@needs_ffmpeg
def test_subtitles_are_written_from_what_the_model_heard(clip, monkeypatch):
    class Segment:
        def __init__(self, start, end, text):
            self.start, self.end, self.text = start, end, text

    class Info:
        language = "en"

    class Model:
        def transcribe(self, samples, language=None, vad_filter=True):
            assert len(samples) > 16000

            return iter([Segment(0, 1.5, " Hello there."), Segment(1.5, 3, " Second line.")]), Info()

    monkeypatch.setattr(AV, "_model", lambda self: Model())
    result = AV().subtitles(str(clip))
    text = open(result["path"], encoding="utf-8").read()

    assert "00:00:00,000 --> 00:00:01,500\nHello there." in text and result["lines"] == 2 and "Second line" in result["text"]


# ------------------------------------------------------------------------------------------------ 3D

trimesh = pytest.importorskip("trimesh")


@pytest.fixture
def cube(tmp_path):
    path = tmp_path / "cube.stl"
    trimesh.creation.box(extents=(20, 20, 20)).export(path)

    return path


def test_mesh_info_convert_scale_centre_measure(cube):
    from riya.media.mesh import Meshes

    m = Meshes()
    info = m.info(str(cube))

    assert info["size_mm"] == [20.0, 20.0, 20.0] and info["watertight"] and info["volume_mm3"] == 8000.0 and info["faces"] == 12
    glb = m.convert(str(cube), "glb")

    assert glb["path"].endswith(".glb") and m.info(glb["path"])["faces"] == 12
    assert m.convert(str(cube), "obj")["path"].endswith(".obj") and m.convert(str(cube), "ply")["path"].endswith(".ply")
    assert m.info(m.scale(str(cube), longest_mm=50)["path"])["size_mm"] == [50.0, 50.0, 50.0]
    assert m.info(m.scale(str(cube), factor=2)["path"])["volume_mm3"] == 64000.0
    assert m.measure(str(cube), [0, 0, 0], [3, 4, 0])["distance_mm"] == 5.0
    assert m.centre(str(cube))["path"].endswith("cube-centred.stl") and cube.exists()

    with pytest.raises(MediaError):
        m.convert(str(cube), "docx")


def test_mesh_repair_fills_a_hole_and_decimate_reduces(tmp_path):
    from riya.media.mesh import Meshes

    sphere = trimesh.creation.icosphere(subdivisions=3)
    holed = trimesh.Trimesh(sphere.vertices, sphere.faces[:-2], process=False)
    path = tmp_path / "holed.stl"
    holed.export(path)
    m = Meshes()

    assert not m.info(str(path))["watertight"]
    fixed = m.repair(str(path))

    assert fixed["watertight"] and m.info(fixed["path"])["watertight"]
    pytest.importorskip("fast_simplification")
    small = m.decimate(fixed["path"], reduce_percent=50)

    assert small["faces"] < len(sphere.faces) * 0.7


def test_mesh_preview_makes_a_picture(cube):
    pytest.importorskip("matplotlib")
    from PIL import Image

    from riya.media.mesh import Meshes

    out = Meshes().preview(str(cube))

    assert Image.open(out["path"]).size[0] > 200


def test_unreadable_model_and_blender_formats_say_so(tmp_path):
    from riya.media.mesh import Meshes

    bad = tmp_path / "bad.stl"
    bad.write_text("not a model")

    with pytest.raises(MediaError):
        Meshes().info(str(bad))

    fbx = tmp_path / "x.fbx"
    fbx.write_bytes(b"1")

    with pytest.raises(MediaError, match="Blender"):
        Meshes().info(str(fbx))
