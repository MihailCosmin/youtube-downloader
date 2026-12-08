"""QueueModel, QueueManager and queue.json (downloads/queue.py), with a fake downloader
whose items are controlled by the test, and once end to end with YoutubeDLP against the
local HTTP server of conftest.py."""
import json
import os
import threading
import time

import pytest
from PySide6.QtCore import QCoreApplication, Qt, QThreadPool
from yt_dlp.utils import DownloadCancelled, DownloadError

from downloads.progress import (CANCELLED, DONE, DOWNLOADING, FAILED, PAUSED, PROCESSING, WAITING,
                                DownloadItem)
from downloads.queue import (FIELD_ROLES, ITEM_ROLE, QueueManager, QueueModel, clean_page_title, load_items,
                             save_items, video_key)


def wait_until(condition, timeout=10.0):
    """Run the Qt event loop until condition() is true."""
    end = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > end:
            raise AssertionError("timed out waiting")
        QCoreApplication.processEvents()
        time.sleep(0.002)
    QCoreApplication.processEvents()


class FakeDownloader:
    """download(url, callback, item_id=, cancel_event=) like YoutubeDLP.download_video.

    URLs ending in 'fail' raise, URLs in self.hold wait for release(url) or a cancel; the
    others finish at once. calls lists the URLs in start order; max_parallel the most
    downloads that ran at the same time."""

    def __init__(self):
        self.calls = []
        self.hold = set()
        self._released = {}
        self._lock = threading.Lock()
        self._active = 0
        self.max_parallel = 0
        self.started = threading.Event()

    def release(self, url):
        self._released.setdefault(url, threading.Event()).set()

    def __call__(self, url, callback, item_id=None, cancel_event=None):
        with self._lock:
            self.calls.append(url)
            self._active += 1
            self.max_parallel = max(self.max_parallel, self._active)
        self.started.set()
        try:
            callback(item_id, {"status": DOWNLOADING, "stage": "starting", "percent": None})
            if url.endswith("fail"):
                raise DownloadError("ERROR: \x1b[0;31mHTTP Error 403: Forbidden\x1b[0m")
            if url in self.hold:
                released = self._released.setdefault(url, threading.Event())
                callback(item_id, {"status": DOWNLOADING, "stage": "video 1/2", "percent": 42.5,
                                   "downloaded_bytes": 425, "total_bytes": 1000})
                while not released.is_set():
                    if cancel_event.is_set():
                        callback(item_id, {"status": CANCELLED})
                        raise DownloadCancelled()
                    time.sleep(0.002)
            callback(item_id, {"status": PROCESSING, "stage": "merging", "percent": 100.0})
            state = {"status": DONE, "stage": "", "percent": 100.0, "filepath": f"/out/{url[-1]}.mp4",
                     "downloaded_bytes": 1000, "total_bytes": 1000}
            callback(item_id, state)
            return state
        finally:
            with self._lock:
                self._active -= 1


@pytest.fixture
def fake():
    return FakeDownloader()


@pytest.fixture
def manager(qapp, fake, tmp_path):
    pool = QThreadPool()
    m = QueueManager(fake, store_path=str(tmp_path / "config" / "queue.json"), pool=pool, save_delay_ms=0)
    finished = []
    m.queue_finished.connect(lambda done, failed: finished.append((done, failed)))
    m.finished_runs = finished
    yield m
    for item in m.items():
        fake.release(item.url)
    m.stop()
    pool.waitForDone(5000)


def statuses(m):
    return [i.status for i in m.items()]


# -- helpers ---------------------------------------------------------------------------
@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "https://youtube.com/watch?v=dQw4w9WgXcQ&list=PL123&index=2",
    "https://m.youtube.com/watch?t=10&v=dQw4w9WgXcQ",
    "https://youtu.be/dQw4w9WgXcQ?t=5",
    "https://www.youtube.com/shorts/dQw4w9WgXcQ",
    "https://www.youtube.com/embed/dQw4w9WgXcQ",
    "https://music.youtube.com/watch?v=dQw4w9WgXcQ",
])
def test_video_key_finds_the_same_video(url):
    assert video_key(url) == "yt:dQw4w9WgXcQ"


def test_video_key_of_other_urls_is_the_url():
    assert video_key("https://www.youtube.com/playlist?list=PL1") == "https://www.youtube.com/playlist?list=PL1"
    assert video_key("http://127.0.0.1:8000/clip.mp4") == "http://127.0.0.1:8000/clip.mp4"
    assert video_key("https://www.youtube.com/watch?v=short") == "https://www.youtube.com/watch?v=short"


def test_clean_page_title():
    assert clean_page_title("(3) Ridichea uriașă | Poveste - YouTube") == "Ridichea uriașă | Poveste"
    assert clean_page_title("(99+) A - B - YouTube") == "A - B"
    assert clean_page_title("Plain") == "Plain"


# -- model -----------------------------------------------------------------------------
def test_model_roles_and_moves(qapp):
    model = QueueModel()
    for name in "abcd":
        model.append(DownloadItem(id=name, url=f"https://x/{name}", title=name.upper() if name != "d" else ""))
    assert model.rowCount() == 4
    index = model.index(0)
    assert model.data(index, Qt.DisplayRole) == "A"
    assert model.data(model.index(3), Qt.DisplayRole) == "https://x/d"  # no title: the URL
    assert model.data(index, Qt.ToolTipRole) == "A\nhttps://x/a"
    assert model.data(index, ITEM_ROLE).id == "a"
    assert model.data(index, FIELD_ROLES["status"]) == WAITING
    assert model.data(index, FIELD_ROLES["url"]) == "https://x/a"
    assert set(FIELD_ROLES) == set(DownloadItem.__dataclass_fields__)
    assert model.roleNames()[FIELD_ROLES["percent"]] == b"percent"

    moves = []
    model.rowsMoved.connect(lambda *args: moves.append((args[1], args[4])))
    assert model.move("a", 3)  # down to the end
    assert [i.id for i in model.items()] == ["b", "c", "d", "a"]
    assert model.move("a", 0)  # back to the top
    assert [i.id for i in model.items()] == ["a", "b", "c", "d"]
    assert model.move("c", 1)
    assert [i.id for i in model.items()] == ["a", "c", "b", "d"]
    assert not model.move("a", 0) and not model.move("zz", 1)
    assert moves == [(0, 4), (3, 0), (2, 1)]

    changed = []
    model.dataChanged.connect(lambda top, bottom, roles: changed.append(top.row()))
    model.update("b", {"status": DOWNLOADING, "percent": 12.5, "id": "ignored"})
    assert changed == [2] and model.find("b").percent == 12.5 and model.find("b").id == "b"
    assert model.remove("c").id == "c" and model.row_of("c") == -1 and model.rowCount() == 3


# -- manager ---------------------------------------------------------------------------
def test_add_skips_videos_already_queued(manager):
    assert manager.add("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "Song") is not None
    assert manager.add("https://youtu.be/dQw4w9WgXcQ") is None
    assert manager.add_entries([("https://www.youtube.com/watch?v=aaaaaaaaaaa", "A"),
                                ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL1", "Song again"),
                                ("https://www.youtube.com/watch?v=bbbbbbbbbbb", "B")]) == 2
    assert [i.title for i in manager.items()] == ["Song", "A", "B"]
    assert statuses(manager) == [WAITING] * 3


def test_runs_items_one_at_a_time_in_order(manager, fake):
    for name in "abc":
        manager.add(f"https://x/{name}")
    progress = []
    manager.item_progress.connect(lambda item_id, state: progress.append(state["status"]))
    assert manager.start()
    assert manager.running
    wait_until(lambda: manager.finished_runs)
    assert fake.calls == ["https://x/a", "https://x/b", "https://x/c"]
    assert fake.max_parallel == 1
    assert statuses(manager) == [DONE] * 3
    assert manager.finished_runs == [(3, 0)]
    assert not manager.running
    item = manager.items()[0]
    assert item.percent == 100.0 and item.filepath == "/out/a.mp4" and item.total_bytes == 1000
    assert PROCESSING in progress and progress[-1] == DONE
    assert manager.overall_progress() == (3, 3, 100.0)
    assert not manager.start()  # nothing left


def test_failed_item_does_not_stop_the_queue(manager, fake):
    manager.add("https://x/a")
    manager.add("https://x/fail")
    manager.add("https://x/c")
    manager.start()
    wait_until(lambda: manager.finished_runs)
    assert statuses(manager) == [DONE, FAILED, DONE]
    assert manager.items()[1].error == "HTTP Error 403: Forbidden"
    assert manager.finished_runs == [(2, 1)]
    manager.retry(manager.items()[1].id)  # fails again, but runs
    wait_until(lambda: len(manager.finished_runs) == 2)
    assert fake.calls.count("https://x/fail") == 2
    assert manager.finished_runs[-1] == (0, 1)


def test_pause_and_start_resume_the_running_item(manager, fake):
    fake.hold.add("https://x/a")
    a = manager.add("https://x/a")
    manager.add("https://x/b")
    manager.start()
    wait_until(lambda: a.percent == 42.5)
    assert a.status == DOWNLOADING and a.stage == "video 1/2"
    assert manager.overall_progress() == (0, 2, 21.2)
    manager.pause()
    assert not manager.running
    wait_until(lambda: a.status == PAUSED)
    assert statuses(manager) == [PAUSED, WAITING]  # the queue stands: b did not start
    assert fake.calls == ["https://x/a"] and a.percent == 42.5
    fake.release("https://x/a")
    assert manager.start()
    wait_until(lambda: manager.finished_runs)
    assert fake.calls == ["https://x/a", "https://x/a", "https://x/b"]
    assert statuses(manager) == [DONE, DONE]


def test_pause_item_lets_the_queue_go_on(manager, fake):
    fake.hold.add("https://x/a")
    a = manager.add("https://x/a")
    b = manager.add("https://x/b")
    manager.start()
    wait_until(lambda: a.percent == 42.5)
    manager.pause_item(a.id)
    wait_until(lambda: manager.finished_runs)
    assert (a.status, b.status) == (PAUSED, DONE)
    assert manager.finished_runs == [(1, 0)]
    fake.release("https://x/a")
    manager.resume(a.id)
    wait_until(lambda: a.status == DONE)


def test_stop_puts_the_running_item_back_to_waiting(manager, fake):
    fake.hold.add("https://x/a")
    a = manager.add("https://x/a")
    manager.start()
    wait_until(lambda: a.percent == 42.5)
    manager.stop()
    wait_until(lambda: manager.current_id is None)
    assert a.status == WAITING and a.speed is None
    assert not manager.finished_runs


def test_cancel_item_skips_it_until_retry(manager, fake):
    fake.hold.add("https://x/a")
    a = manager.add("https://x/a")
    b = manager.add("https://x/b")
    c = manager.add("https://x/c")
    manager.cancel_item(c.id)  # a waiting item
    manager.start()
    wait_until(lambda: a.percent == 42.5)
    manager.cancel_item(a.id)  # the running item
    wait_until(lambda: manager.finished_runs)
    assert statuses(manager) == [CANCELLED, DONE, CANCELLED]
    assert manager.overall_progress() == (1, 1, 100.0)
    fake.release("https://x/a")
    manager.retry(a.id)
    wait_until(lambda: a.status == DONE)
    assert c.status == CANCELLED


def test_download_now_interrupts_and_goes_first(manager, fake):
    fake.hold.add("https://x/a")
    a = manager.add("https://x/a")
    manager.add("https://x/b")
    manager.start()
    wait_until(lambda: a.percent == 42.5)
    now = manager.download_now("https://x/now", "Now")
    assert manager.items()[0] is now and now.title == "Now"
    wait_until(lambda: len(fake.calls) >= 2)
    fake.release("https://x/a")  # the second run of 'a' goes through
    wait_until(lambda: manager.finished_runs)
    assert fake.calls == ["https://x/a", "https://x/now", "https://x/a", "https://x/b"]
    assert statuses(manager) == [DONE, DONE, DONE]


def test_download_now_of_a_queued_video_moves_it_to_the_top(manager, fake):
    manager.add("https://www.youtube.com/watch?v=aaaaaaaaaaa")
    b = manager.add("https://www.youtube.com/watch?v=bbbbbbbbbbb")
    assert manager.download_now("https://youtu.be/bbbbbbbbbbb") is b
    assert manager.items()[0] is b
    wait_until(lambda: manager.finished_runs)
    assert fake.calls[0] == b.url


def test_download_now_when_idle_runs_only_what_waits(manager, fake):
    manager.download_now("https://x/a")
    wait_until(lambda: manager.finished_runs)
    assert fake.calls == ["https://x/a"]
    assert manager.finished_runs == [(1, 0)]


def test_remove_running_item_goes_on_with_the_next(manager, fake):
    fake.hold.add("https://x/a")
    a = manager.add("https://x/a")
    manager.add("https://x/b")
    manager.start()
    wait_until(lambda: a.percent == 42.5)
    manager.remove(a.id)
    assert [i.url for i in manager.items()] == ["https://x/b"]
    wait_until(lambda: manager.finished_runs)
    assert statuses(manager) == [DONE]


def test_move_and_clear_finished(manager, fake):
    for name in "abc":
        manager.add(f"https://x/{name}")
    c = manager.items()[2]
    manager.move_up(c.id)
    manager.move_up(c.id)
    manager.move_up(c.id)  # already at the top
    assert [i.url[-1] for i in manager.items()] == ["c", "a", "b"]
    manager.move_down(c.id)
    assert [i.url[-1] for i in manager.items()] == ["a", "c", "b"]
    manager.move(c.id, 99)
    assert [i.url[-1] for i in manager.items()] == ["a", "b", "c"]
    manager.cancel_item(manager.items()[1].id)
    manager.start()
    wait_until(lambda: manager.finished_runs)
    assert manager.clear_finished() == 2
    assert [(i.url[-1], i.status) for i in manager.items()] == [("b", CANCELLED)]


# -- persistence -----------------------------------------------------------------------
def test_queue_is_saved_and_restored(manager, fake, qapp, tmp_path):
    fake.hold.add("https://x/b")
    manager.add("https://x/a", "A")
    b = manager.add("https://x/b", "B")
    manager.add("https://x/c", "C")
    manager.start()
    wait_until(lambda: b.percent == 42.5)
    wait_until(lambda: os.path.isfile(manager.store_path))
    manager.save()
    with open(manager.store_path, encoding="utf-8") as handle:
        data = json.load(handle)
    assert data["version"] == 1
    assert [(i["title"], i["status"]) for i in data["items"]] == [("A", DONE), ("B", DOWNLOADING), ("C", WAITING)]

    restored = QueueManager(fake, store_path=manager.store_path, pool=QThreadPool())
    assert restored.load() == 3
    items = restored.items()
    assert [(i.title, i.status) for i in items] == [("A", DONE), ("B", WAITING), ("C", WAITING)]
    assert items[0].filepath == "/out/a.mp4" and items[1].speed is None and items[1].id == b.id
    assert not restored.running


def test_shutdown_saves_the_running_item_as_waiting(manager, fake):
    fake.hold.add("https://x/a")
    a = manager.add("https://x/a")
    manager.start()
    wait_until(lambda: a.percent == 42.5)
    manager.shutdown(wait_ms=5000)
    assert [i.status for i in load_items(manager.store_path)] == [WAITING]


def test_load_items_handles_missing_and_broken_files(tmp_path):
    path = tmp_path / "queue.json"
    assert load_items(str(path)) == []
    path.write_text("{not json", encoding="utf-8")
    assert load_items(str(path)) == []
    assert not path.exists() and (tmp_path / "queue.json.bad").exists()
    path.write_text(json.dumps({"version": 1, "items": [
        {"url": "https://x/a", "status": "processing", "stage": "merging", "speed": 3.0, "unknown": 1},
        {"title": "no url"},
        {"id": "p", "url": "https://x/p", "status": "paused", "percent": 40.0},
        {"id": "w", "url": "https://x/w", "status": "bogus"},
    ]}), encoding="utf-8")
    items = load_items(str(path))
    assert [(i.url, i.status, i.stage) for i in items] == [
        ("https://x/a", WAITING, ""), ("https://x/p", PAUSED, ""), ("https://x/w", WAITING, "")]
    assert items[0].id and items[0].speed is None and items[1].percent == 40.0


def test_save_items_creates_the_folder(tmp_path):
    path = tmp_path / "new" / "queue.json"
    save_items(str(path), [DownloadItem(id="a", url="https://x/a", title="Ä")])
    assert load_items(str(path))[0].title == "Ä"
    assert not (tmp_path / "new" / "queue.json.tmp").exists()


# -- end to end ------------------------------------------------------------------------
def test_manager_with_youtube_dlp(qapp, server, ydl, tmp_path):
    y, out = ydl
    pool = QThreadPool()
    prepared = []
    m = QueueManager(y.download_video, prepare=lambda: prepared.append(1),
                     store_path=str(tmp_path / "queue.json"), pool=pool, save_delay_ms=0)
    finished = []
    m.queue_finished.connect(lambda done, failed: finished.append((done, failed)))
    m.add(f"{server}/clip.mp4", "Clip")
    m.add(f"{server}/missing.mp4", "Missing")
    assert m.start()
    wait_until(lambda: finished, timeout=60)
    pool.waitForDone(5000)
    clip, missing = m.items()
    assert (clip.status, missing.status) == (DONE, FAILED)
    assert clip.percent == 100.0 and os.path.dirname(clip.filepath) == str(out)
    assert os.path.getsize(clip.filepath) == clip.total_bytes
    assert "404" in missing.error
    assert finished == [(1, 1)] and len(prepared) == 2
