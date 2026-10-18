"""A small local website for driving a real browser in tests."""

import shutil
import subprocess
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

INDEX = """<!doctype html><html><head><title>RIYA Test Page</title></head><body>
<h1>Welcome</h1><p>Some intro text for the agent to read.</p>
<form onsubmit="document.getElementById('out').textContent='Hello, '+document.getElementById('name').value; return false;">
  <label>Your name <input id="name" placeholder="type your name"></label>
  <button type="submit">Greet me</button>
</form>
<div id="out"></div>
<a href="/second.html" target="_blank">Open second page</a>
<button onclick="document.getElementById('out').textContent='clicked plain button'">Plain button</button>
<div id="host"></div>
<script>
 const root = document.getElementById('host').attachShadow({mode:'open'});
 root.innerHTML = '<button id="deep">Shadow button</button>';
 root.getElementById('deep').onclick = () => document.getElementById('out').textContent = 'shadow clicked';
</script>
<video id="v" src="/clip.webm" width="160" height="120" loop></video>
</body></html>"""

RESULTS = """<!doctype html><title>results</title>
<ytd-video-renderer><a id="video-title" title="Lofi beats to relax" href="/watch1">Lofi beats to relax</a>
 <ytd-channel-name><a>Chill Channel</a></ytd-channel-name><div id="metadata-line">1M views</div></ytd-video-renderer>
<ytd-video-renderer><a id="video-title" title="Second result" href="/watch2">Second result</a>
 <ytd-channel-name><a>Other</a></ytd-channel-name></ytd-video-renderer>"""


def make_clip(path: Path) -> bool:
    if not shutil.which("ffmpeg"):
        return False

    done = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=20:size=160x120:rate=10",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=20", "-c:v", "libvpx", "-b:v", "50k", "-c:a", "libopus",
         str(path)], capture_output=True)

    return done.returncode == 0


def serve(folder: Path):
    (folder / "index.html").write_text(INDEX)
    (folder / "second.html").write_text("<html><head><title>Second Page</title></head><body>2</body></html>")
    (folder / "results.html").write_text(RESULTS)
    make_clip(folder / "clip.webm")

    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    # Threaded: Chromium keeps connections open, which would block shutdown().
    ThreadingHTTPServer.daemon_threads = True
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()

    return server, f"http://127.0.0.1:{server.server_port}"
