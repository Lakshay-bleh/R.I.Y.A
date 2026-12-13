"""Images with Pillow: info, describe (vision), resize/crop/rotate/flip/convert/compress, colour changes, text and watermarks, collage, thumbnails, OCR, background removal, batches, edit by words."""

from __future__ import annotations

import io
import os
import re
from pathlib import Path

from riya.media.base import IMAGE_EXT, MediaError, free_name, human, note, out_path, pick, resolve

FORMATS = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP", "gif": "GIF", "bmp": "BMP", "tiff": "TIFF", "tif": "TIFF", "pdf": "PDF"}


def _pil():
    try:
        from PIL import Image

        return Image

    except ImportError as error:  # pragma: no cover
        raise MediaError("Image tools need Pillow: pip install pillow") from error


def _color(value):
    return value or "white"


_SESSIONS: dict = {}


def background_session(new_session):
    """The small general model (about 170 MB): rembg's own default is 1 GB and too heavy for a busy laptop.
    RIYA_BACKGROUND_MODEL picks another (isnet-general-use, birefnet-general, bria-rmbg)."""

    name = os.environ.get("RIYA_BACKGROUND_MODEL", "u2net")

    if name not in _SESSIONS:
        _SESSIONS[name] = new_session(name)

    return _SESSIONS[name]


class Images:
    def __init__(self, vision=None, ocr=None):
        self._vision = vision
        self._ocr = ocr

    # ------------------------------------------------------------------ open / save

    def _open(self, ref):
        Image = _pil()
        path = pick(ref, "image")

        if path.suffix.lower() == ".heic":
            raise MediaError("HEIC pictures need the pillow-heif package; convert it on the phone or install pillow-heif.")

        image = Image.open(path)
        image.load()

        return path, image

    def _save(self, image, src: Path, tag: str, fmt: str | None = None, dest: str | None = None, quality: int = 92) -> Path:
        ext = "." + fmt.lower().lstrip(".") if fmt else src.suffix
        ext = ".jpg" if ext == ".jpeg" else ext
        out = out_path(src, tag, ext, dest)
        name = FORMATS.get(out.suffix.lower().lstrip("."), "PNG")

        if name in ("JPEG", "BMP") and image.mode in ("RGBA", "LA", "P"):
            image = image.convert("RGB")

        kwargs = {"quality": quality} if name in ("JPEG", "WEBP") else {}

        if name == "JPEG":
            kwargs["optimize"] = True

        image.save(out, name, **kwargs)
        note(out)

        return out

    def _done(self, src: Path, out: Path, what: str) -> dict:
        return {"path": str(out), "used": str(src), "size": human(out.stat().st_size),
                "message": f"{what} Saved as {out.name} ({human(out.stat().st_size)}); {src.name} is untouched."}

    # ------------------------------------------------------------------ info / describe / ocr

    def info(self, path: str = "this") -> dict:
        src, im = self._open(path)
        note(src)
        exif = {}

        try:
            from PIL.ExifTags import TAGS

            exif = {TAGS.get(k, k): str(v)[:60] for k, v in (im.getexif() or {}).items() if TAGS.get(k) in ("Make", "Model", "DateTime", "Orientation")}

        except Exception:
            pass

        return {"path": str(src), "width": im.width, "height": im.height, "format": im.format, "mode": im.mode, "size": human(src.stat().st_size), "exif": exif,
                "summary": f"{src.name}: {im.width} by {im.height} pixels, {im.format}, {human(src.stat().st_size)}."}

    def describe(self, path: str = "this", question: str = "") -> dict:
        src, im = self._open(path)
        note(src)
        buffer = io.BytesIO()
        im.convert("RGB").save(buffer, "PNG")

        if self._vision is None:
            from riya.local.vision import VisionModel

            self._vision = VisionModel()

        try:
            text = self._vision.describe(buffer.getvalue(), question or "Describe this picture in two or three plain sentences: what it shows, the colours, any text.")

        except Exception as error:
            raise MediaError(f"I could not look at the picture: {error}") from error

        return {"path": str(src), "description": text, "summary": text}

    def ocr(self, path: str = "this") -> dict:
        src, _im = self._open(path)
        note(src)

        if self._ocr is None:
            from riya.eyes.screen import Eyes

            self._ocr = Eyes().ocr

        try:
            lines = self._ocr(str(src))

        except Exception as error:
            raise MediaError(f"Reading text from the picture failed: {error}") from error

        text = "\n".join(line["text"] for line in lines)

        return {"path": str(src), "text": text, "lines": len(lines), "summary": text[:400] if text else f"I see no text in {src.name}."}

    # ------------------------------------------------------------------ single operations (operate on a PIL image)

    @staticmethod
    def op_resize(im, width=None, height=None, percent=None, **_):
        Image = _pil()

        if percent:
            width, height = round(im.width * percent / 100), round(im.height * percent / 100)

        elif width and not height:
            height = round(im.height * width / im.width)

        elif height and not width:
            width = round(im.width * height / im.height)

        if not width or not height:
            raise MediaError("Say how big: a width, a height or a percent.")

        return im.resize((max(1, int(width)), max(1, int(height))), Image.LANCZOS)

    @staticmethod
    def op_crop(im, left=None, top=None, right=None, bottom=None, aspect=None, **_):
        if aspect:
            if isinstance(aspect, str):
                if aspect.lower() == "square":
                    aspect = 1.0

                else:
                    a, b = re.split(r"[:x/]", aspect)
                    aspect = float(a) / float(b)

            w, h = im.width, im.height

            if w / h > aspect:
                nw = round(h * aspect)
                box = ((w - nw) // 2, 0, (w - nw) // 2 + nw, h)

            else:
                nh = round(w / aspect)
                box = (0, (h - nh) // 2, w, (h - nh) // 2 + nh)

            return im.crop(box)

        box = (int(left or 0), int(top or 0), int(right or im.width), int(bottom or im.height))

        if box[2] <= box[0] or box[3] <= box[1]:
            raise MediaError("That crop box is empty.")

        return im.crop(box)

    @staticmethod
    def op_rotate(im, degrees=90, **_):
        # positive = clockwise, as a person says it
        return im.rotate(-float(degrees), expand=True)

    @staticmethod
    def op_flip(im, direction="horizontal", **_):
        Image = _pil()

        return im.transpose(Image.FLIP_TOP_BOTTOM if str(direction).startswith("v") else Image.FLIP_LEFT_RIGHT)

    @staticmethod
    def _enhance(im, cls, factor):
        from PIL import ImageEnhance

        alpha = im.getchannel("A") if im.mode in ("RGBA", "LA") else None
        out = getattr(ImageEnhance, cls)(im.convert("RGB")).enhance(float(factor))

        if alpha is not None:
            out.putalpha(alpha)

        return out

    def op_brightness(self, im, factor=1.3, **_):
        return self._enhance(im, "Brightness", factor)

    def op_contrast(self, im, factor=1.3, **_):
        return self._enhance(im, "Contrast", factor)

    def op_saturation(self, im, factor=1.3, **_):
        return self._enhance(im, "Color", factor)

    @staticmethod
    def op_grayscale(im, **_):
        return im.convert("L").convert("RGB")

    @staticmethod
    def op_blur(im, radius=3, **_):
        from PIL import ImageFilter

        return im.filter(ImageFilter.GaussianBlur(float(radius)))

    @staticmethod
    def op_sharpen(im, **_):
        from PIL import ImageFilter

        return im.filter(ImageFilter.UnsharpMask(radius=2, percent=160, threshold=2))

    @staticmethod
    def op_text(im, text="", position="bottom-right", size=None, color="white", opacity=255, **_):
        from PIL import Image, ImageDraw, ImageFont

        base = im.convert("RGBA")
        layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        px = int(size or max(14, base.width // 24))

        try:
            font = ImageFont.load_default(size=px)

        except TypeError:  # pragma: no cover
            font = ImageFont.load_default()

        box = draw.textbbox((0, 0), text, font=font)
        tw, th = box[2] - box[0], box[3] - box[1]
        pad = max(8, px // 2)
        where = str(position).lower()
        x = pad if "left" in where else (base.width - tw - pad if "right" in where else (base.width - tw) // 2)
        y = pad if "top" in where else (base.height - th - pad * 2 if "bottom" in where else (base.height - th) // 2)

        if where == "center":
            x, y = (base.width - tw) // 2, (base.height - th) // 2

        from PIL import ImageColor

        try:
            rgb = ImageColor.getrgb(str(color))[:3]

        except ValueError:
            rgb = (255, 255, 255)

        draw.text((x + 2, y + 2), text, font=font, fill=(0, 0, 0, int(opacity) // 2))
        draw.text((x, y), text, font=font, fill=rgb + (int(opacity),))

        return Image.alpha_composite(base, layer)

    @staticmethod
    def op_watermark(im, text="RIYA", **kw):
        return Images.op_text(im, text=text, position=kw.get("position", "center"), opacity=kw.get("opacity", 110), size=kw.get("size"), color=kw.get("color", "white"))

    OPS = ("resize", "crop", "rotate", "flip", "brightness", "contrast", "saturation", "grayscale", "blur", "sharpen", "text", "watermark")

    def apply(self, im, ops: list[dict]):
        for step in ops:
            name = step.get("op")

            if name not in self.OPS:
                raise MediaError(f"I don't know the picture operation '{name}'.")

            im = getattr(self, "op_" + name)(im, **{k: v for k, v in step.items() if k != "op"})

        return im

    # ------------------------------------------------------------------ tools

    def edit(self, path: str = "this", ops=None, format: str = "", dest: str = "", quality: int = 92) -> dict:
        """Apply a list of operations in order, e.g. [{"op":"brightness","factor":1.3},{"op":"crop","aspect":"square"}]; one new file, the original stays."""

        src, im = self._open(path)
        ops = ops or []
        out = self._save(self.apply(im, ops), src, "edited", format or None, dest or None, quality)

        return self._done(src, out, f"Applied {', '.join(o.get('op', '?') for o in ops) or 'no changes'}.")

    def resize(self, path="this", width=None, height=None, percent=None, dest=""):
        src, im = self._open(path)
        out = self._save(self.op_resize(im, width=width, height=height, percent=percent), src, "resized", None, dest or None)

        return self._done(src, out, f"Resized from {im.width}x{im.height}.")

    def convert(self, path="this", format="png", dest=""):
        src, im = self._open(path)

        if format.lower().lstrip(".") not in FORMATS:
            raise MediaError(f"I can't make {format} pictures. Try png, jpg, webp, gif, bmp, tiff or pdf.")

        out = self._save(im, src, "converted", format, dest or None)

        return self._done(src, out, f"Converted to {format}.")

    def compress(self, path="this", quality=70, max_side=None, dest=""):
        """Make the file smaller: lower JPEG/WebP quality and, if asked, a maximum width or height."""

        src, im = self._open(path)
        Image = _pil()

        if max_side and max(im.size) > max_side:
            scale = max_side / max(im.size)
            im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)

        fmt = None if src.suffix.lower() in (".jpg", ".jpeg", ".webp") else ("jpg" if im.mode != "RGBA" else None)
        out = self._save(im, src, "small", fmt, dest or None, int(quality))
        before, after = src.stat().st_size, out.stat().st_size

        return self._done(src, out, f"Smaller: {human(before)} to {human(after)}.")

    def thumbnail(self, path="this", size=256, dest=""):
        src, im = self._open(path)
        im = im.copy()
        im.thumbnail((int(size), int(size)))
        out = self._save(im, src, "thumb", None, dest or None)

        return self._done(src, out, f"Thumbnail {im.width}x{im.height}.")

    def collage(self, paths, columns=2, cell=400, dest=""):
        Image = _pil()

        if isinstance(paths, str):
            paths = [paths]

        files = [pick(p, "image") for p in paths]

        if len(files) < 2:
            raise MediaError("A collage needs at least two pictures.")

        cols = max(1, min(int(columns), len(files)))
        rows = -(-len(files) // cols)
        cell = int(cell)
        sheet = Image.new("RGB", (cols * cell, rows * cell), "white")

        for i, f in enumerate(files):
            im = Image.open(f).convert("RGB")
            im.thumbnail((cell, cell))
            sheet.paste(im, ((i % cols) * cell + (cell - im.width) // 2, (i // cols) * cell + (cell - im.height) // 2))

        out = out_path(files[0], "collage", ".jpg", dest or None)
        sheet.save(out, "JPEG", quality=90)
        note(out)

        return self._done(files[0], out, f"Collage of {len(files)} pictures in {rows} row(s).")

    def remove_background(self, path="this", dest=""):
        src, im = self._open(path)

        try:
            from rembg import new_session, remove

        except ImportError:
            raise MediaError("Background removal needs the rembg package and a 170 MB model, which are not installed. Install with: pip install rembg onnxruntime; it downloads the model once.")

        out = out_path(src, "nobg", ".png", dest or None)
        remove(im, session=background_session(new_session)).save(out, "PNG")
        note(out)

        return self._done(src, out, "Background removed.")

    def batch(self, folder: str, ops=None, format: str = "", out_folder: str = "", quality: int = 85, max_side: int | None = None) -> dict:
        """Do the same edits to every picture in a folder; results go to a new subfolder, originals stay."""

        root = resolve(folder)

        if not root.is_dir():
            raise MediaError(f"{folder} is not a folder.")

        files = sorted(f for f in root.iterdir() if f.is_file() and f.suffix.lower() in IMAGE_EXT and f.suffix.lower() != ".heic")

        if not files:
            raise MediaError("No pictures in that folder.")

        target = resolve(out_folder) if out_folder else free_name(root / "riya-output")
        target.mkdir(parents=True, exist_ok=True)
        Image = _pil()
        done, before, after = [], 0, 0

        for f in files:
            im = Image.open(f)
            im.load()
            im = self.apply(im, ops or [])

            if max_side and max(im.size) > max_side:
                scale = max_side / max(im.size)
                im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)

            out = self._save(im, f, "out", format or None, str(target), quality)
            done.append(out.name)
            before += f.stat().st_size
            after += out.stat().st_size

        return {"folder": str(target), "count": len(done), "files": done[:20], "before": human(before), "after": human(after),
                "message": f"Did {len(done)} picture(s) into {target} ({human(before)} to {human(after)}); the originals are untouched."}

    # ------------------------------------------------------------------ edit by words

    def edit_by_words(self, path: str = "this", instruction: str = "", dest: str = "") -> dict:
        ops, fmt, leftover = parse_edit(instruction)

        if not ops and not fmt:
            raise MediaError("I could not turn that into picture edits. Try: brighter, darker, more contrast, black and white, blur, sharpen, crop to a square, rotate right, flip, resize to 800 wide, smaller, convert to png.")

        src, im = self._open(path)
        im = self.apply(im, [o for o in ops if o["op"] != "compress"])
        quality = 70 if any(o["op"] == "compress" for o in ops) else 92
        out = self._save(im, src, "edited", fmt, dest or None, quality)
        said = ", ".join(o["op"] for o in ops) + (f", to {fmt}" if fmt else "")
        extra = f" I did not understand: {', '.join(leftover)}." if leftover else ""

        result = self._done(src, out, f"Did: {said}.{extra}")
        result["ops"] = ops

        return result


# ---------------------------------------------------------------------- parsing "make it brighter and crop to a square"

def parse_edit(text: str):
    t = " " + re.sub(r"[.!?]+$", "", text.lower().strip()) + " "
    t = re.sub(r"\b(please|can you|could you|make it|make the picture|make this|make the image|the picture|the image|photo|it|this)\b", " ", t)
    ops, fmt, left = [], None, []
    t = re.sub(r"black (?:and|&) white", "black-and-white", t)
    text = re.sub(r"(?i)black (?:and|&) white", "black-and-white", text)

    for clause in re.split(r"\s*(?:,| and then | then | and | also | & )\s*", t):
        c = " " + clause.strip() + " "

        if not c.strip():
            continue

        n = re.search(r"(\d+(?:\.\d+)?)", c)

        if re.search(r"\b(brighter|lighter|brighten|more light)\b", c):
            ops.append({"op": "brightness", "factor": 1.4 if "much" in c or "lot" in c else 1.25})

        elif re.search(r"\b(darker|dim|darken|less bright)\b", c):
            ops.append({"op": "brightness", "factor": 0.7})

        elif re.search(r"\b(more contrast|higher contrast|punchier|contrast up)\b", c):
            ops.append({"op": "contrast", "factor": 1.4})

        elif re.search(r"\b(less contrast|lower contrast|flatter)\b", c):
            ops.append({"op": "contrast", "factor": 0.7})

        elif re.search(r"\b(vivid|more colou?r|more saturated|colou?rful|saturate)\b", c):
            ops.append({"op": "saturation", "factor": 1.5})

        elif re.search(r"\b(less colou?r|muted|desaturate|less saturated|washed)\b", c):
            ops.append({"op": "saturation", "factor": 0.5})

        elif re.search(r"\b(black-and-white|black and white|black & white|grayscale|greyscale|monochrome|b&w|gray|grey)\b", c):
            ops.append({"op": "grayscale"})

        elif re.search(r"\b(blur|blurry|blurred|soften)\b", c):
            ops.append({"op": "blur", "radius": float(n.group(1)) if n else 4})

        elif re.search(r"\b(sharper|sharpen|sharp|crisper)\b", c):
            ops.append({"op": "sharpen"})

        elif re.search(r"\bcrop\b", c):
            ratio = re.search(r"(\d+)\s*(?::|x|by)\s*(\d+)", c)

            if "square" in c:
                ops.append({"op": "crop", "aspect": "square"})

            elif ratio:
                ops.append({"op": "crop", "aspect": f"{ratio.group(1)}:{ratio.group(2)}"})

            else:
                left.append(clause.strip())

        elif re.search(r"\brotate\b|\bturn\b", c):
            degrees = float(n.group(1)) if n else 90

            if re.search(r"\bleft|counter|anti", c):
                degrees = -degrees

            elif "upside" in c or "around" in c:
                degrees = 180

            ops.append({"op": "rotate", "degrees": degrees})

        elif re.search(r"\b(flip|mirror)\b", c):
            ops.append({"op": "flip", "direction": "vertical" if re.search(r"vertical|upside|top", c) else "horizontal"})

        elif re.search(r"\b(smaller|compress|lighter file|reduce (?:the )?size|shrink)\b", c) and not re.search(r"\d", c):
            ops.append({"op": "compress"})
            ops.append({"op": "resize", "percent": 60})

        elif re.search(r"\b(resize|scale|shrink|make)\b.*\b(wide|width|px|pixels|tall|height|percent|%|half)\b|\bhalf\b", c):
            if "half" in c:
                ops.append({"op": "resize", "percent": 50})

            elif n and re.search(r"%|percent", c):
                ops.append({"op": "resize", "percent": float(n.group(1))})

            elif n and re.search(r"tall|height", c):
                ops.append({"op": "resize", "height": int(float(n.group(1)))})

            elif n:
                ops.append({"op": "resize", "width": int(float(n.group(1)))})

            else:
                left.append(clause.strip())

        elif (m := re.search(r"\b(?:convert|save|export|turn)(?: it)?(?: in| in to| into| to| as)\s+(png|jpe?g|webp|gif|bmp|tiff?|pdf)\b", c)):
            fmt = m.group(1)

        elif re.search(r"\b(?:add|put|write|stamp)(?: the)? (?:text|caption|watermark|words)\s+\S", c):
            m = re.search(r"\b(?:add|put|write|stamp)(?: the)? (?:text|caption|watermark|words)\s+[\"']?(.+?)[\"']?\s*$", text.strip().rstrip(".!?"), re.I)
            ops.append({"op": "watermark" if "watermark" in c else "text", "text": (m.group(1) if m else clause).strip()})

        elif clause.strip():
            left.append(clause.strip())

    return ops, fmt, left
