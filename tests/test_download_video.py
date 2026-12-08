"""YoutubeDLP.download_video end to end against a local HTTP server (no network):
structured progress, final state, and cancel keeping the .part file."""
import os
import threading

import pytest
from yt_dlp.utils import DownloadCancelled, DownloadError

from conftest import CLIP_SIZE as SIZE
from downloads.progress import CANCELLED, DONE, DOWNLOADING, FAILED

# Fixtures 'server' (local HTTP server with clip.mp4) and 'ydl' are in conftest.py


def test_download_reports_structured_progress(server, ydl):
    y, out = ydl
    states = []
    final = y.download_video(f"{server}/clip.mp4", lambda item_id, state: states.append((item_id, state)),
                             item_id="item-1")
    assert {item_id for item_id, _ in states} == {"item-1"}
    assert states[0][1]["stage"] == "starting"
    downloading = [s for _, s in states if s["status"] == DOWNLOADING and s["percent"] is not None]
    assert downloading, states
    percents = [s["percent"] for s in downloading]
    assert percents == sorted(percents)
    assert downloading[-1]["total_bytes"] == SIZE
    assert final["status"] == DONE and states[-1][1] == final
    assert final["percent"] == 100.0
    assert os.path.isfile(final["filepath"]) and os.path.dirname(final["filepath"]) == str(out)
    assert final["downloaded_bytes"] == final["total_bytes"] == SIZE


def test_qt_style_signal_is_accepted(server, ydl):
    y, _ = ydl

    class FakeSignal:
        def __init__(self):
            self.calls = []

        def emit(self, item_id, state):
            self.calls.append((item_id, state))

    signal = FakeSignal()
    url = f"{server}/clip.mp4"
    y.download_video(url, signal)
    assert signal.calls and signal.calls[-1][0] == url  # item id defaults to the URL


def test_cancel_keeps_part_file(server, ydl):
    y, out = ydl
    y.update_dl_ops("ratelimit", 512 * 1024)  # slow enough that the download is still running
    cancel = threading.Event()
    states = []

    def on_progress(item_id, state):
        states.append(state)
        if state["status"] == DOWNLOADING and state["downloaded_bytes"]:
            cancel.set()

    with pytest.raises(DownloadCancelled):
        y.download_video(f"{server}/clip.mp4", on_progress, cancel_event=cancel)
    assert states[-1]["status"] == CANCELLED
    parts = [f for f in os.listdir(out) if f.endswith(".part")]
    assert parts, os.listdir(out)
    assert 0 < os.path.getsize(out / parts[0]) < SIZE


def test_cancel_method(server, ydl):
    y, _ = ydl
    y.update_dl_ops("ratelimit", 512 * 1024)

    def on_progress(item_id, state):
        if state["downloaded_bytes"]:
            y.cancel()

    with pytest.raises(DownloadCancelled):
        y.download_video(f"{server}/clip.mp4", on_progress)


def test_failure_is_reported(server, ydl):
    y, _ = ydl
    states = []
    with pytest.raises(DownloadError):
        y.download_video(f"{server}/missing.mp4", lambda i, s: states.append(s))
    assert states[-1]["status"] == FAILED
    assert "404" in states[-1]["error"]
