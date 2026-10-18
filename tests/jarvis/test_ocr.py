import pytest

from riya.tools.builtin import ocr


def render(tmp_path, text="Save Document"):
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (640, 200), "white")
    ImageDraw.Draw(image).text((40, 70), text, fill="black", font=ImageFont.load_default(size=48))
    path = tmp_path / "shot.png"
    image.save(path)

    return str(path)


def test_missing_image(tmp_path):
    with pytest.raises(FileNotFoundError):
        ocr.screen_read_text(path=str(tmp_path / "nope.png"))


def test_no_engine_message(monkeypatch, tmp_path):
    monkeypatch.setitem(__import__("sys").modules, "rapidocr_onnxruntime", None)
    monkeypatch.setattr(ocr, "have", lambda name: False)

    with pytest.raises(RuntimeError, match="No OCR engine"):
        ocr.read_image(render(tmp_path))


def test_find_filters_lines(monkeypatch, tmp_path):
    lines = [{"text": "Save Document", "x": 1, "y": 2, "confidence": 1.0},
             {"text": "Cancel", "x": 3, "y": 4, "confidence": 1.0}]
    monkeypatch.setattr(ocr, "read_image", lambda path: ("fake", lines))

    result = ocr.screen_read_text(find="  save ", path=render(tmp_path))

    assert [l["text"] for l in result["lines"]] == ["Save Document"]


def test_real_engine_reads_rendered_text(tmp_path):
    pytest.importorskip("rapidocr_onnxruntime")
    pytest.importorskip("PIL")

    result = ocr.screen_read_text(find="save", path=render(tmp_path))

    assert result["engine"] == "rapidocr"
    assert result["lines"] and "save" in result["lines"][0]["text"].lower()
    assert 0 < result["lines"][0]["x"] < 640
