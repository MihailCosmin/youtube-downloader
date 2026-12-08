import functools
import os
import shutil
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src"
sys.path.insert(0, str(SRC))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # Qt tests need no screen
# The offscreen plugin has no fonts of its own (every text width would be wrong); use the system ones.
if os.name == "nt" and Path("C:/Windows/Fonts").is_dir():
    os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

CLIP_SIZE = 3 * 1024 * 1024

# Test temp folders go on D: when it exists (C: is small); removed after the run.
D_TEMP = Path("D:/ClaudeTemp/youtube-downloader/pytest")


def pytest_configure(config):
    if not config.option.basetemp and Path("D:/").exists():
        D_TEMP.parent.mkdir(parents=True, exist_ok=True)
        config.option.basetemp = str(D_TEMP)


def pytest_unconfigure(config):
    if config.option.basetemp and Path(config.option.basetemp) == D_TEMP and os.environ.get("KEEP_TEST_TEMP") != "1":
        shutil.rmtree(D_TEMP, ignore_errors=True)


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class QuietServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        pass  # the client closing the connection on cancel is expected


@pytest.fixture
def server(tmp_path):
    """Local HTTP server with a CLIP_SIZE byte clip.mp4 (no network needed)."""
    root = tmp_path / "www"
    root.mkdir()
    (root / "clip.mp4").write_bytes(os.urandom(CLIP_SIZE))
    httpd = QuietServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(root)))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def ydl(tmp_path):
    """YoutubeDLP that downloads into tmp_path/out, every progress update kept."""
    from ytb.youtube import YoutubeDLP
    out = tmp_path / "out"
    out.mkdir()
    y = YoutubeDLP()
    y.update_dl_ops("download_location", str(out))
    y.update_dl_ops("http_chunk_size", 256 * 1024)  # several progress updates for a small file
    y.progress_interval = 0  # keep every update for the test
    return y, out


@pytest.fixture(scope="session")
def qapp():
    """The Qt application of the test run (offscreen)."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app