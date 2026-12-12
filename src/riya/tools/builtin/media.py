"""Files and media tools: files.*, doc.*, image.*, media.* (video and audio), mesh.* (3D)."""

from __future__ import annotations

from functools import wraps

from riya.media.base import MediaError, note, pick
from riya.tools.definition import Tool


def _p(kind: str, description: str, **extra) -> dict:
    return {"type": kind, "description": description, **extra}


PATH = _p("string", "File path, a file name, or 'this' for the file just talked about (else the newest in Downloads)")
DEST = _p("string", "Where to save the result (optional; default: next to the original, never over it)")
NUM = "number"


def _plain(handler):
    """A media error is a sentence for the person, not a stack trace."""

    @wraps(handler)
    def go(*args, **kwargs):
        try:
            return handler(*args, **kwargs)

        except MediaError as error:
            raise RuntimeError(str(error)) from None

    return go


def _tool(name, description, handler, props=None, required=(), risk="low", caps=("read",), category="media"):
    return Tool(
        name=name,
        description=description,
        handler=_plain(handler),
        input_schema={"type": "object", "properties": props or {}, "required": list(required)},
        metadata={"version": "1.0.0", "author": "RIYA", "category": category, "tags": ["builtin", category], "capabilities": list(caps),
                  "input_description": ", ".join(props or {}) or "No arguments.", "output_description": "Result of the action.", "risk": risk},
    )


def create_media_tools(files=None, docs=None, images=None, av=None, meshes=None) -> list[Tool]:
    from riya.media.av import AV
    from riya.media.docs import Docs
    from riya.media.files import Files
    from riya.media.images import Images
    from riya.media.mesh import Meshes

    f = files or Files()
    d = docs or Docs()
    im = images or Images()
    a = av or AV()
    m = meshes or Meshes()

    def resolve_this(kind=""):
        path = pick("this", kind or None)

        return {"path": str(path), "message": f"By 'this' I mean {path.name}."}

    # numbers from a model may arrive as strings
    def num(v):
        return None if v in (None, "") else float(v)

    return [
        # ---------------------------------------------------------------- files
        _tool("files.which", "Which file 'this' means right now (the one just mentioned, opened or created, else the newest in Downloads). Say it to the person before changing it.",
              resolve_this, {"kind": _p("string", "image, video, audio, document, model, pdf (optional)")}, [], "safe", category="files"),
        _tool("files.create", "Create a new text file (refuses to overwrite).", f.create, {"path": _p("string", "New file path"), "content": _p("string", "Text")}, ["path"], "moderate", ["write"], "files"),
        _tool("files.mkdir", "Create a folder.", f.mkdir, {"path": _p("string", "Folder path")}, ["path"], "low", ["write"], "files"),
        _tool("files.read", "Read a text or code file (or describe a folder).", f.read, {"path": PATH, "max_chars": _p("integer", "Limit, default 20000")}, ["path"], "safe", category="files"),
        _tool("files.edit", "Replace text in a file. Default: a new file '-edited' next to it and the original stays; replace_original=true changes it in place (old version kept in the trash, undoable).",
              lambda path, find, replace, replace_original=False: f.edit(path, find, replace, bool(replace_original)),
              {"path": PATH, "find": _p("string", "Text to find"), "replace": _p("string", "Replacement"), "replace_original": _p("boolean", "Change the original in place")}, ["path", "find", "replace"], "moderate", ["write"], "files"),
        _tool("files.append", "Add text to the end of a file (the old version is kept for undo).", f.append, {"path": PATH, "text": _p("string", "Text to add")}, ["path", "text"], "moderate", ["write"], "files"),
        _tool("files.move", "Move a file or folder (undoable).", f.move, {"path": PATH, "to": _p("string", "Destination folder or path")}, ["path", "to"], "moderate", ["write"], "files"),
        _tool("files.copy", "Copy a file or folder.", f.copy, {"path": PATH, "to": _p("string", "Destination folder or path")}, ["path", "to"], "low", ["write"], "files"),
        _tool("files.rename", "Rename a file or folder in place (undoable).", f.rename, {"path": PATH, "name": _p("string", "New name")}, ["path", "name"], "moderate", ["write"], "files"),
        _tool("files.delete", "Delete to the RIYA trash (never erased; undoable with files.restore).", f.delete, {"path": PATH}, ["path"], "dangerous", ["write", "delete"], "files"),
        _tool("files.restore", "Bring something back from the trash by its id.", f.restore, {"id": _p("string", "Trash id"), "overwrite": _p("boolean", "Replace what is there now (it goes to the trash)")}, ["id"], "moderate", ["write"], "files"),
        _tool("files.trash", "List what is in the RIYA trash.", f.trash_list, {}, [], "safe", category="files"),
        _tool("files.search", "Find files by name words, text inside them, kind (image, video, pdf, document...), age and size.",
              lambda folder="~", name="", content="", kind="", newer_than_days=None, older_than_days=None, min_mb=None, max_mb=None, limit=30:
              f.search(folder, name, content, kind, num(newer_than_days), num(older_than_days), num(min_mb), num(max_mb), int(limit)),
              {"folder": _p("string", "Where to look, default home"), "name": _p("string", "Words in the file name"), "content": _p("string", "Text inside the file"),
               "kind": _p("string", "image, video, audio, pdf, document, spreadsheet, code, archive, model"), "newer_than_days": _p(NUM, "Changed within this many days"),
               "older_than_days": _p(NUM, "Not changed for this many days"), "min_mb": _p(NUM, "At least this big"), "max_mb": _p(NUM, "At most this big"), "limit": _p("integer", "How many")}, [], "safe", category="files"),
        _tool("files.size", "How big a folder is, and what takes the space.", f.folder_size, {"path": _p("string", "Folder, default Downloads")}, [], "safe", category="files"),
        _tool("files.duplicates", "Find duplicate files in a folder (same content).", f.duplicates, {"folder": _p("string", "Folder, default Downloads")}, [], "safe", category="files"),
        _tool("files.describe_folder", "What is in a folder: counts by kind, size, newest files.", f.describe_folder, {"path": _p("string", "Folder, default Downloads")}, [], "safe", category="files"),
        _tool("files.zip", "Zip files or a folder into a new .zip.", f.zip, {"paths": _p("array", "Paths to zip", items={"type": "string"}), "dest": DEST}, ["paths"], "low", ["write"], "files"),
        _tool("files.unzip", "Unzip an archive into a new folder.", f.unzip, {"path": PATH, "to": _p("string", "Folder to extract into (optional)")}, ["path"], "low", ["write"], "files"),
        _tool("files.open", "Open a file with its default app on the screen.", f.open, {"path": PATH}, ["path"], "low", ["write"], "files"),

        # ---------------------------------------------------------------- documents
        _tool("doc.read", "Read the text of a PDF, Word, Excel, PowerPoint, text or code file (then summarise it yourself).", d.read, {"path": PATH, "max_chars": _p("integer", "Limit, default 12000")}, ["path"], "safe", category="documents"),
        _tool("doc.summary", "Quick outline of a document: kind, pages, words, headings and how it starts.", d.summary, {"path": PATH}, ["path"], "safe", category="documents"),
        _tool("doc.tables", "Extract tables (rows) from a spreadsheet (xlsx, csv) or a Word document.", d.tables, {"path": PATH, "sheet": _p("string", "Sheet name (optional)"), "max_rows": _p("integer", "Rows per table")}, ["path"], "safe", category="documents"),
        _tool("doc.create", "Create a document, sheet or deck from a description. By extension: .docx ('# ' lines are headings), .xlsx/.csv (rows or comma lines), .pptx (slides split by a --- line), .pdf, .txt, .md.",
              d.create, {"path": _p("string", "New file path with extension"), "content": _p("string", "The text or rows"), "title": _p("string", "Title"), "rows": _p("array", "Rows for a sheet", items={"type": "array"})}, ["path"], "low", ["write"], "documents"),

        # ---------------------------------------------------------------- images
        _tool("image.info", "Size, format and details of a picture.", im.info, {"path": PATH}, [], "safe", category="images"),
        _tool("image.describe", "Look at a picture with the local vision model and say what is in it (or answer a question about it).", im.describe, {"path": PATH, "question": _p("string", "A question about it (optional)")}, [], "safe", category="images"),
        _tool("image.ocr", "Read the text in a picture.", im.ocr, {"path": PATH}, [], "safe", category="images"),
        _tool("image.edit_words", "Edit a picture from plain words, e.g. 'make it brighter and crop to a square', 'black and white', 'rotate right', 'smaller', 'convert to png'. Saves a new file.", im.edit_by_words, {"path": PATH, "instruction": _p("string", "What to do, in words"), "dest": DEST}, ["instruction"], "low", ["write"], "images"),
        _tool("image.edit", "Apply operations in order. ops: resize(width,height,percent) crop(aspect|left,top,right,bottom) rotate(degrees) flip(direction) brightness/contrast/saturation(factor) grayscale blur(radius) sharpen text(text,position,size,color) watermark(text).",
              im.edit, {"path": PATH, "ops": _p("array", "List of {op, ...} steps", items={"type": "object"}), "format": _p("string", "Output format, e.g. png"), "dest": DEST}, ["ops"], "low", ["write"], "images"),
        _tool("image.resize", "Resize a picture (width, height or percent).", im.resize, {"path": PATH, "width": _p("integer", "Pixels wide"), "height": _p("integer", "Pixels tall"), "percent": _p(NUM, "Percent of the size"), "dest": DEST}, [], "low", ["write"], "images"),
        _tool("image.convert", "Convert a picture to png, jpg, webp, gif, bmp, tiff or pdf.", im.convert, {"path": PATH, "format": _p("string", "Target format"), "dest": DEST}, ["format"], "low", ["write"], "images"),
        _tool("image.compress", "Make a picture's file smaller (lower quality, optional max side).", im.compress, {"path": PATH, "quality": _p("integer", "1-95, default 70"), "max_side": _p("integer", "Longest side in pixels"), "dest": DEST}, [], "low", ["write"], "images"),
        _tool("image.thumbnail", "Make a small thumbnail.", im.thumbnail, {"path": PATH, "size": _p("integer", "Longest side, default 256"), "dest": DEST}, [], "low", ["write"], "images"),
        _tool("image.collage", "Join several pictures into one collage.", im.collage, {"paths": _p("array", "Pictures", items={"type": "string"}), "columns": _p("integer", "Columns"), "cell": _p("integer", "Cell size in pixels"), "dest": DEST}, ["paths"], "low", ["write"], "images"),
        _tool("image.remove_background", "Remove the background of a picture (needs the rembg package; says so when missing).", im.remove_background, {"path": PATH, "dest": DEST}, [], "low", ["write"], "images"),
        _tool("image.batch", "Do the same edits (ops as in image.edit), resize (max_side) or conversion to every picture in a folder; results go to a new subfolder.",
              im.batch, {"folder": _p("string", "Folder of pictures"), "ops": _p("array", "Edit steps", items={"type": "object"}), "format": _p("string", "Output format"), "max_side": _p("integer", "Longest side"), "quality": _p("integer", "Quality"), "out_folder": _p("string", "Output folder")}, ["folder"], "low", ["write"], "images"),

        # ---------------------------------------------------------------- video and audio
        _tool("media.info", "Duration, size, codecs and resolution of a video or audio file.", a.info, {"path": PATH}, [], "safe", category="media"),
        _tool("media.trim", "Cut a video or audio file from start to end (seconds or 1:30), or for a duration. New file.", a.trim, {"path": PATH, "start": _p("string", "Start, e.g. 5 or 0:05"), "end": _p("string", "End"), "duration": _p("string", "Length"), "dest": DEST}, [], "low", ["write"], "media"),
        _tool("media.merge", "Join videos (or audio files) one after another.", a.merge, {"paths": _p("array", "Files in order", items={"type": "string"}), "dest": DEST}, ["paths"], "low", ["write"], "media"),
        _tool("media.convert", "Convert video or audio to another format (mp4, webm, mkv, mp3, wav, m4a, ogg...).", a.convert, {"path": PATH, "format": _p("string", "Target format"), "dest": DEST}, ["format"], "low", ["write"], "media"),
        _tool("media.compress", "Make a video smaller (H.264). Higher crf = smaller and rougher (default 28).", a.compress, {"path": PATH, "crf": _p("integer", "18-35"), "dest": DEST}, [], "low", ["write"], "media"),
        _tool("media.resize", "Change the resolution of a video (height like 720).", a.resize, {"path": PATH, "height": _p("integer", "Pixels tall"), "width": _p("integer", "Pixels wide"), "dest": DEST}, [], "low", ["write"], "media"),
        _tool("media.extract_audio", "Pull the sound out of a video (mp3 by default).", a.extract_audio, {"path": PATH, "format": _p("string", "mp3, wav, m4a"), "dest": DEST}, [], "low", ["write"], "media"),
        _tool("media.speed", "Change the speed of a video or audio file (2 = twice as fast, 0.5 = half).", a.speed, {"path": PATH, "factor": _p(NUM, "0.25 to 8"), "dest": DEST}, ["factor"], "low", ["write"], "media"),
        _tool("media.mute", "Remove the sound from a video.", a.mute, {"path": PATH, "dest": DEST}, [], "low", ["write"], "media"),
        _tool("media.frames", "Save still frames from a video (every N seconds, or a count) into a new folder.", a.frames, {"path": PATH, "every_seconds": _p(NUM, "One frame every N seconds"), "count": _p("integer", "Or this many frames"), "dest": DEST}, [], "low", ["write"], "media"),
        _tool("media.gif", "Make an animated GIF from part of a video.", a.gif, {"path": PATH, "start": _p("string", "Start"), "duration": _p("string", "Seconds"), "width": _p("integer", "Width"), "dest": DEST}, [], "low", ["write"], "media"),
        _tool("media.normalise", "Even out the loudness of an audio or video file.", a.normalise, {"path": PATH, "dest": DEST}, [], "low", ["write"], "media"),
        _tool("media.subtitles", "Write subtitles (.srt) for a video or audio file by listening to it (local speech model); burn=true also puts them on the picture.", a.subtitles, {"path": PATH, "language": _p("string", "Language code or empty to detect"), "burn": _p("boolean", "Also make a video with the words on it"), "dest": DEST}, [], "low", ["write"], "media"),
        _tool("media.record_screen", "Record the screen for some seconds into a video file.", lambda seconds=5, dest="": a.record_screen(seconds, dest), {"seconds": _p("integer", "How long, up to 300"), "dest": DEST}, [], "moderate", ["write", "screen"], "media"),

        # ---------------------------------------------------------------- 3D
        _tool("mesh.info", "Vertices, faces, size in mm, volume and whether the 3D model is watertight.", m.info, {"path": PATH}, [], "safe", category="3d"),
        _tool("mesh.convert", "Convert a 3D model between stl, obj, glb, ply, off (and fbx/blend if Blender is installed).", m.convert, {"path": PATH, "format": _p("string", "Target format"), "dest": DEST}, ["format"], "low", ["write"], "3d"),
        _tool("mesh.scale", "Scale a 3D model by a factor, or to a longest side in mm.", m.scale, {"path": PATH, "factor": _p(NUM, "Scale factor"), "longest_mm": _p(NUM, "Make the longest side this many mm"), "dest": DEST}, [], "low", ["write"], "3d"),
        _tool("mesh.repair", "Repair a 3D model: merge points, fix normals, fill holes.", m.repair, {"path": PATH, "dest": DEST}, [], "low", ["write"], "3d"),
        _tool("mesh.decimate", "Reduce triangles of a 3D model (faces to keep, or percent to remove).", m.decimate, {"path": PATH, "faces": _p("integer", "Faces to keep"), "reduce_percent": _p(NUM, "Percent to remove, default 50"), "dest": DEST}, [], "low", ["write"], "3d"),
        _tool("mesh.centre", "Move a 3D model so its middle is at the origin.", m.centre, {"path": PATH, "dest": DEST}, [], "low", ["write"], "3d"),
        _tool("mesh.measure", "Measure a 3D model (width/depth/height in mm, area), or the distance between two points.", m.measure, {"path": PATH, "point_a": _p("array", "x,y,z", items={"type": "number"}), "point_b": _p("array", "x,y,z", items={"type": "number"})}, [], "safe", category="3d"),
        _tool("mesh.preview", "Render a picture (PNG) of a 3D model.", m.preview, {"path": PATH, "dest": DEST}, [], "low", ["write"], "3d"),
    ]
