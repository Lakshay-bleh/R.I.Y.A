# Files and media

Everything here keeps the original: a result is a new file next to it (`photo-edited.jpg`, `clip-trim.mp4`), never over it.
Deleting goes to the RIYA trash (`~/.riya/trash`), is recorded in the change history and can be undone (`riya undo`, or "restore <id>").
"This" means the file just talked about (opened, created, found), else the newest file in Downloads; the answer always names the file it used.

| Area | Tools | Needs |
| --- | --- | --- |
| Files | `files.create/read/edit/append/move/copy/rename/delete/restore/trash/search/size/duplicates/describe_folder/zip/unzip/open/which` | nothing |
| Documents | `doc.read/summary/tables/create` for PDF, Word, Excel, CSV, PowerPoint, text, code | pypdf, python-docx, openpyxl, python-pptx |
| Pictures | `image.info/describe/ocr/edit_words/edit/resize/convert/compress/thumbnail/collage/remove_background/batch` | Pillow; describe uses the local vision model; OCR reuses the screen reader; background removal needs `pip install rembg onnxruntime` (170 MB model, not installed by default) |
| Video / audio | `media.info/trim/merge/convert/compress/resize/extract_audio/speed/mute/frames/gif/normalise/subtitles/record_screen` | ffmpeg and ffprobe; subtitles use the faster-whisper model in `~/.riya/models/whisper` (`small`, or `RIYA_SUBTITLE_MODEL`) |
| 3D | `mesh.info/convert/scale/repair/decimate/centre/measure/preview` for STL, OBJ, GLB, PLY, OFF | trimesh, networkx (repair), fast-simplification (decimate), matplotlib (preview); `.fbx`/`.blend` need Blender |

`pip install riya[media]` installs the Python parts.

Editing by words: "make it brighter and crop to a square" becomes brightness + crop; it understands brighter/darker, more/less contrast, vivid/muted,
black and white, blur, sharpen, crop to square or 16:9, rotate left/right/N degrees, flip, resize to N wide/tall/percent/half, smaller, convert to png, add text.

Screen recording tries GNOME's screencast service, then ffmpeg on X11, and otherwise says how to record by hand (Ctrl+Alt+Shift+R on GNOME).

Spoken: "make this picture smaller", "convert this video to mp4", "how big is my Downloads folder", "find the PDF about rent", "what's in this image",
"add subtitles to this video", "how big is this 3D model", "extract the audio from this video", "summarize this PDF", "unzip this". Deleting, moving and
renaming are left to the agent, which asks first.
