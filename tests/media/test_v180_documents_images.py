"""1.8 DOCUMENTS and IMAGES."""

import pytest

import riya.media.images as images_module

from riya.media.base import MediaError
from riya.media.docs import Docs
from riya.media.images import Images, parse_edit

PIL = pytest.importorskip("PIL")


def test_documents_round_trip(tmp_path):
    pytest.importorskip("pypdf")
    pytest.importorskip("docx")
    pytest.importorskip("openpyxl")
    pytest.importorskip("pptx")
    d = Docs()
    pdf = d.create(str(tmp_path / "a.pdf"), "The rent is due on the first (every month).\nSecond line.", "Lease")["path"]
    word = d.create(str(tmp_path / "a.docx"), "# Plan\nBuy milk\n- eggs", "Shopping")["path"]
    sheet = d.create(str(tmp_path / "a.xlsx"), "name,qty\napple,3\npear,4")["path"]
    deck = d.create(str(tmp_path / "a.pptx"), "Intro\nhello\n---\nSecond\nworld")["path"]

    assert "rent is due" in d.read(pdf)["text"] and d.read(pdf)["pages"] == 1
    assert "Buy milk" in d.read(word)["text"] and "Shopping" in d.read(word)["text"]
    table = d.tables(sheet)["tables"][0]

    assert table["header"] == ["name", "qty"] and table["rows"] == [["apple", 3], ["pear", 4]]
    assert "Slide 2" in d.read(deck)["text"] and "world" in d.read(deck)["text"]
    assert "PDF" in d.summary(pdf)["summary"] and d.summary(sheet)["words"] > 0


def test_csv_text_and_code_are_read(tmp_path):
    (tmp_path / "t.csv").write_text("a,b\n1,2\n")
    (tmp_path / "c.py").write_text("print('hi')\n")
    d = Docs()

    assert d.tables(str(tmp_path / "t.csv"))["tables"][0]["rows"] == [["1", "2"]]
    assert "print" in d.read(str(tmp_path / "c.py"))["text"] and "code file" in d.summary(str(tmp_path / "c.py"))["summary"]


@pytest.fixture
def photo(tmp_path):
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (400, 200), (40, 80, 160))
    ImageDraw.Draw(im).rectangle([20, 20, 120, 120], fill=(250, 100, 20))
    path = tmp_path / "photo.jpg"
    im.save(path, quality=95)

    return path


def test_image_operations_keep_the_original(photo):
    from PIL import Image

    images = Images()
    before = photo.read_bytes()

    assert "400 by 200" in images.info(str(photo))["summary"]
    assert Image.open(images.resize(str(photo), width=100)["path"]).size == (100, 50)
    assert Image.open(images.resize(str(photo), percent=50)["path"]).size == (200, 100)
    assert Image.open(images.edit(str(photo), [{"op": "crop", "aspect": "square"}])["path"]).size == (200, 200)
    assert Image.open(images.edit(str(photo), [{"op": "rotate", "degrees": 90}])["path"]).size == (200, 400)
    assert Image.open(images.convert(str(photo), "png")["path"]).format == "PNG"
    assert Image.open(images.thumbnail(str(photo), 64)["path"]).width == 64
    small = images.compress(str(photo), quality=20)

    assert (photo.parent / "photo-small.jpg").stat().st_size < photo.stat().st_size and small["size"]
    assert photo.read_bytes() == before


def test_colour_text_and_filter_operations(photo):
    from PIL import Image

    images = Images()
    base = Image.open(photo).convert("RGB")
    bright = Image.open(images.edit(str(photo), [{"op": "brightness", "factor": 1.5}])["path"]).convert("RGB")
    gray = Image.open(images.edit(str(photo), [{"op": "grayscale"}])["path"]).convert("RGB")

    assert sum(bright.getpixel((300, 150))) > sum(base.getpixel((300, 150)))
    r, g, b = gray.getpixel((300, 150))

    assert abs(r - g) < 3 and abs(g - b) < 3

    for op in ({"op": "blur"}, {"op": "sharpen"}, {"op": "contrast", "factor": 1.4}, {"op": "saturation", "factor": 0.5}, {"op": "flip"},
               {"op": "text", "text": "hello"}, {"op": "watermark", "text": "RIYA"}):
        assert images.edit(str(photo), [op])["path"]

    with pytest.raises(MediaError):
        images.edit(str(photo), [{"op": "explode"}])


def test_edit_by_words_is_turned_into_operations():
    ops, fmt, left = parse_edit("make it brighter and crop to a square")

    assert [o["op"] for o in ops] == ["brightness", "crop"] and ops[1]["aspect"] == "square" and not left
    assert parse_edit("black and white, rotate left, flip it")[0] == [{"op": "grayscale"}, {"op": "rotate", "degrees": -90.0}, {"op": "flip", "direction": "horizontal"}]
    assert parse_edit("resize to 800 wide and convert to png")[0:2] == ([{"op": "resize", "width": 800}], "png")
    assert parse_edit("make it half the size")[0] == [{"op": "resize", "percent": 50}]
    assert parse_edit("add the text Hello World")[0] == [{"op": "text", "text": "Hello World"}]
    assert parse_edit("crop to 16:9")[0][0]["aspect"] == "16:9"
    assert parse_edit("do something weird")[2] == ["do something weird"]


def test_edit_by_words_end_to_end(photo):
    from PIL import Image

    result = Images().edit_by_words(str(photo), "make it brighter and crop to a square")

    assert Image.open(result["path"]).size == (200, 200) and "untouched" in result["message"]

    with pytest.raises(MediaError):
        Images().edit_by_words(str(photo), "sing me a song")


def test_collage_batch_and_background_removal_message(photo, tmp_path):
    from PIL import Image

    images = Images()
    (tmp_path / "two.png").write_bytes(b"")
    Image.new("RGB", (300, 300), "red").save(tmp_path / "two.png")
    collage = images.collage([str(photo), str(tmp_path / "two.png")], columns=2, cell=100)

    assert Image.open(collage["path"]).size == (200, 100)
    out = images.batch(str(tmp_path), [{"op": "grayscale"}], max_side=50)

    assert out["count"] >= 2 and all(Image.open(tmp_path / "riya-output" / n).width <= 50 for n in out["files"])

    try:
        import rembg  # noqa: F401

    except ImportError:
        with pytest.raises(MediaError, match="rembg"):
            images.remove_background(str(photo))


def test_describe_and_ocr_use_the_models_given(photo):
    class Vision:
        def describe(self, png, question=None):
            assert png[:4] == b"\x89PNG"

            return "A blue picture with an orange square."

    images = Images(vision=Vision(), ocr=lambda path: [{"text": "HELLO", "box": [0, 0, 1, 1]}, {"text": "WORLD", "box": [0, 1, 1, 1]}])

    assert images.describe(str(photo))["description"].startswith("A blue")
    assert images.ocr(str(photo))["text"] == "HELLO\nWORLD"


def test_background_removal_uses_the_light_model_once(monkeypatch):
    made = []
    monkeypatch.setattr(images_module, "_SESSIONS", {})
    monkeypatch.delenv("RIYA_BACKGROUND_MODEL", raising=False)
    first = images_module.background_session(lambda name: made.append(name) or name)

    assert first == "u2net" and images_module.background_session(lambda name: made.append(name)) == "u2net"
    assert made == ["u2net"]


def test_remove_the_background_is_a_fast_intent():
    from riya.wake.intents import match

    for said in ("remove the background", "remove the background of this picture", "erase the background from the latest photo"):
        intent = match(said, system="linux")
        assert intent is not None and intent.name == "remove background"

    seen = []
    assert match("remove the background").run(lambda tool, args: seen.append((tool, args)) or {"message": "Background removed."}) == "Background removed."
    assert seen == [("image.remove_background", {"path": "this"})]
