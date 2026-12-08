"""DownloadsPanel, QueueView and QueueDelegate (widgets/downloads), offscreen, with the fake
downloader of test_queue.py: action bar per page, row buttons, selection, Delete, paste,
reorder, context menu, painting of every state."""
import threading

import pytest
from PySide6.QtCore import QPoint, Qt, QThreadPool
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QStyle, QStyleOptionViewItem

from downloads.progress import CANCELLED, DONE, DOWNLOADING, FAILED, PAUSED, PROCESSING, WAITING
from downloads.queue import ID_MIME, ITEM_ROLE, QueueManager
from test_queue import FakeDownloader, wait_until
from widgets.downloads import DownloadsPanel
from themes.theme import accent_color
from widgets.downloads.delegate import RowColors
from widgets.downloads.page import classify_page
from widgets.downloads.rows import MOVE_UP, PAUSE, REMOVE, RETRY


def yt(n: int) -> str:
    return f"https://www.youtube.com/watch?v=video{n:06d}"


PLAYLIST_URL = "https://www.youtube.com/playlist?list=PLtest"
PLAYLIST_ENTRIES = [(yt(101), "Harap Alb"), (yt(102), "Pinocchio"), (yt(103), "Ivan Turbinca")]


class Reader:
    """read_playlist for the panel: returns PLAYLIST_ENTRIES, counts its calls; URLs with
    'broken' fail."""

    def __init__(self):
        self.calls = []
        self._lock = threading.Lock()

    def __call__(self, url):
        with self._lock:
            self.calls.append(url)
        if "broken" in url:
            raise RuntimeError("ERROR: This playlist does not exist")
        return list(PLAYLIST_ENTRIES)


@pytest.fixture
def fake():
    return FakeDownloader()


@pytest.fixture
def env(qapp, fake):
    pool = QThreadPool()
    manager = QueueManager(fake, store_path=None, pool=pool)
    messages, opened = [], []
    reader = Reader()
    panel = DownloadsPanel(manager, read_playlist=reader, pool=pool, notify=messages.append,
                           open_page=opened.append)
    panel._prefetch.setInterval(0)
    panel.resize(380, 700)
    panel.show()
    QTest.qWaitForWindowExposed(panel)
    env = type("Env", (), dict(panel=panel, manager=manager, messages=messages, opened=opened, reader=reader,
                                view=panel.view, fake=fake))
    yield env
    for item in manager.items():
        fake.release(item.url)
    manager.stop()
    pool.waitForDone(5000)
    panel.close()
    panel.deleteLater()


def option_for(view, row):
    option = QStyleOptionViewItem()
    option.rect = view.visualRect(view.model().index(row, 0))
    option.font = view.font()
    option.fontMetrics = view.fontMetrics()
    option.state = QStyle.State_Enabled
    return option


def button_center(view, row, action) -> QPoint:
    item = view.model().index(row, 0).data(ITEM_ROLE)
    for name, rect in view.delegate.button_rects(option_for(view, row), item):
        if name == action:
            return rect.center()
    raise AssertionError(f"no {action} button on row {row}")


# -- action bar ----------------------------------------------------------------------------
def test_action_bar_enables_only_what_fits_the_page(env):
    bar = env.panel.action_bar
    env.panel.set_page(classify_page("https://www.youtube.com/", "YouTube"))
    assert not bar.download_now_button.isEnabled()
    assert not bar.add_button.isEnabled()
    assert not bar.playlist_button.isEnabled()
    assert bar.caption.text() == "Nothing to download on this page"

    env.panel.set_page(classify_page(yt(1) + "&t=10s", "(2) The Giant Radish | Story - YouTube"))
    assert bar.download_now_button.isEnabled() and bar.add_button.isEnabled()
    assert not bar.playlist_button.isEnabled()
    assert bar.page_title.full_text() == "The Giant Radish | Story"
    assert bar.page_title.toolTip() == "The Giant Radish | Story"

    bar.add_button.click()
    assert [(i.url, i.title) for i in env.manager.items()] == [(yt(1), "The Giant Radish | Story")]
    assert bar.add_button.text() == "In the queue" and not bar.add_button.isEnabled()
    env.panel.add_page_video()
    assert env.messages[-1] == "Already in the queue"

    env.manager.remove(env.manager.items()[0].id)
    assert bar.add_button.isEnabled() and bar.add_button.text() == "Add to queue"


def test_playlist_count_is_shown_and_add_playlist_fills_the_queue(env):
    bar = env.panel.action_bar
    env.panel.set_page(classify_page(PLAYLIST_URL, "Stories - YouTube"))
    assert bar.playlist_button.isEnabled()
    assert not bar.download_now_button.isEnabled() and not bar.add_button.isEnabled()
    wait_until(lambda: bar.playlist_button.text() == "Add playlist (3)")
    assert env.reader.calls == [PLAYLIST_URL]

    bar.playlist_button.click()  # read already: added at once, not read again
    assert [i.url for i in env.manager.items()] == [u for u, _ in PLAYLIST_ENTRIES]
    assert env.messages[-1] == "3 of 3 playlist videos added to the queue"
    assert env.reader.calls == [PLAYLIST_URL]
    bar.playlist_button.click()
    assert env.messages[-1] == "0 of 3 playlist videos added to the queue"


def test_add_playlist_before_the_count_is_known_reads_then_adds(env):
    env.panel._prefetch.setInterval(60_000)  # no prefetch: the click starts the read
    bar = env.panel.action_bar
    url = yt(5) + "&list=PLmix"
    env.panel.set_page(classify_page(url, "Song - YouTube"))
    assert bar.download_now_button.isEnabled() and bar.playlist_button.isEnabled()
    bar.playlist_button.click()
    assert bar.playlist_button.text() == "Reading playlist…" and not bar.playlist_button.isEnabled()
    wait_until(lambda: len(env.manager.items()) == 3)
    assert env.reader.calls == [url]  # the page URL: Mix playlists need the video
    assert bar.playlist_button.text() == "Add playlist (3)" and bar.playlist_button.isEnabled()


def test_unreadable_playlist_tells_the_user(env):
    env.panel._prefetch.setInterval(60_000)
    env.panel.set_page(classify_page("https://www.youtube.com/playlist?list=PLbroken", "x"))
    env.panel.add_page_playlist()
    wait_until(lambda: env.messages and "could not be read" in env.messages[-1])
    assert env.manager.items() == []
    assert env.panel.action_bar.playlist_button.text() == "Add playlist"


def test_download_now_puts_the_video_on_top_selects_it_and_runs(env):
    env.manager.add(yt(1), "first")
    env.fake.hold.add(yt(2))
    env.panel.set_page(classify_page(yt(2), "Second - YouTube"))
    env.panel.action_bar.download_now_button.click()
    items = env.manager.items()
    assert [i.url for i in items] == [yt(2), yt(1)]
    assert env.view.selected_ids() == [items[0].id]
    wait_until(lambda: items[0].status == DOWNLOADING and items[0].percent == 42.5)
    # the running row is taller (progress bar line) than a waiting one
    assert env.view.visualRect(env.view.model().index(0, 0)).height() > \
        env.view.visualRect(env.view.model().index(1, 0)).height()
    assert env.panel.start_button.text() == "Pause queue"
    env.fake.release(yt(2))
    env.fake.release(yt(1))
    wait_until(lambda: [i.status for i in items] == [DONE, DONE])
    assert env.panel.start_button.text() == "Start queue"
    assert env.panel.overall_bar.text().startswith("2/2")
    assert env.messages[-1] == "Queue finished: 2 done"


# -- rows ----------------------------------------------------------------------------------
def test_row_button_click_acts_without_changing_the_selection(env):
    env.manager.add(yt(1), "one")
    env.manager.add(yt(2), "two")
    view = env.view
    QTest.mouseMove(view.viewport(), view.visualRect(view.model().index(1, 0)).center())
    QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.NoModifier, button_center(view, 1, MOVE_UP))
    assert [i.title for i in env.manager.items()] == ["two", "one"]
    assert view.selected_ids() == []
    QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.NoModifier, button_center(view, 0, REMOVE))
    assert [i.title for i in env.manager.items()] == ["one"]


def test_click_selects_and_never_removes(env):
    for n in range(3):
        env.manager.add(yt(n), f"video {n}")
    view = env.view
    QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.NoModifier,
                     view.visualRect(view.model().index(1, 0)).topLeft() + QPoint(40, 10))
    assert len(env.manager.items()) == 3
    assert view.selected_ids() == [env.manager.items()[1].id]
    QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.ControlModifier,
                     view.visualRect(view.model().index(2, 0)).topLeft() + QPoint(40, 10))
    assert view.selected_ids() == [i.id for i in env.manager.items()[1:]]
    QTest.keyClick(view, Qt.Key_Delete)
    assert [i.title for i in env.manager.items()] == ["video 0"]


def test_pause_button_of_the_running_row(env):
    env.fake.hold.add(yt(1))
    item = env.manager.download_now(yt(1), "running")
    wait_until(lambda: item.percent == 42.5)
    view = env.view
    QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.NoModifier, button_center(view, 0, PAUSE))
    wait_until(lambda: item.status == PAUSED)
    assert env.manager.current_id is None


def test_paste_adds_videos_and_playlists(env):
    QGuiApplication.clipboard().setText(f"{yt(1)}\n{yt(2)}&list=PLx {yt(1)} https://example.com/a {PLAYLIST_URL}")
    QTest.keyClick(env.view, Qt.Key_V, Qt.ControlModifier)
    wait_until(lambda: len(env.manager.items()) == 5)
    assert [i.url for i in env.manager.items()] == [yt(1), yt(2)] + [u for u, _ in PLAYLIST_ENTRIES]
    env.panel.add_text(yt(1))
    assert env.messages[-1] == "Already in the queue"
    env.panel.add_text("nothing")
    assert env.messages[-1] == "No YouTube link to add"


def test_reorder_by_drop_position(env):
    for n in range(5):
        env.manager.add(yt(n), str(n))
    ids = [i.id for i in env.manager.items()]
    data = env.manager.model.mimeData([env.manager.model.index(1), env.manager.model.index(3)])
    assert bytes(data.data(ID_MIME)).decode().split("\n") == [ids[1], ids[3]]
    env.manager.move_items([ids[3], ids[1]], 0)  # dragged to the top, queue order kept
    assert [i.title for i in env.manager.items()] == ["1", "3", "0", "2", "4"]
    env.manager.move_items([ids[1]], 5)  # below the last row
    assert [i.title for i in env.manager.items()] == ["3", "0", "2", "4", "1"]
    env.manager.move_items([ids[0], ids[2]], 4)  # before '1'
    assert [i.title for i in env.manager.items()] == ["3", "4", "0", "2", "1"]
    view = env.view
    rect = view.visualRect(view.model().index(1, 0))
    assert view.drop_row(rect.topLeft() + QPoint(5, 2)) == 1
    assert view.drop_row(rect.bottomLeft() + QPoint(5, -2)) == 2
    assert view.drop_row(QPoint(5, view.viewport().height() - 2)) == 5


def test_context_menu_of_a_failed_row(env, monkeypatch):
    env.manager.add(yt(1) + "&fail")
    item = env.manager.items()[0]
    env.manager.start()
    wait_until(lambda: item.status == FAILED)
    shown = []

    def choose(label):
        def exec_menu(menu, pos):
            shown.append([a.text() for a in menu.actions() if not a.isSeparator()])
            return next(a for a in menu.actions() if a.text() == label)
        return exec_menu

    monkeypatch.setattr(env.panel, "_exec_menu", choose("Open video page"))
    pos = env.view.visualRect(env.view.model().index(0, 0)).center()
    env.panel._context_menu(pos)
    assert shown[-1] == ["Retry", "Download now", "Move up", "Move down", "Remove from queue", "Copy URL",
                         "Open video page", "Paste URL(s)"]
    assert env.opened == [item.url]
    monkeypatch.setattr(env.panel, "_exec_menu", choose("Copy URL"))
    env.panel._context_menu(pos)
    assert QGuiApplication.clipboard().text() == item.url
    env.fake.hold.add(item.url)
    monkeypatch.setattr(env.panel, "_exec_menu", choose("Retry"))
    env.panel._context_menu(pos)
    wait_until(lambda: item.status == DOWNLOADING)


def test_context_menu_of_several_rows(env, monkeypatch):
    for n in range(3):
        env.manager.add(yt(n), str(n))
    env.view.selectAll()
    monkeypatch.setattr(env.panel, "_exec_menu",
                        lambda menu, pos: next(a for a in menu.actions() if a.text() == "Remove 3 items"))
    env.panel._context_menu(env.view.visualRect(env.view.model().index(0, 0)).center())
    assert env.manager.items() == []


def test_every_state_paints(env):
    model = env.manager.model
    states = [
        dict(status=WAITING),
        dict(status=DOWNLOADING, stage="video 1/2", percent=50.0, downloaded_bytes=5_000_000,
             total_bytes=10_000_000, speed=1_000_000, eta=5),
        dict(status=DOWNLOADING, stage="starting", percent=None),
        dict(status=PROCESSING, stage="merging", percent=100.0),
        dict(status=PAUSED, percent=30.0),
        dict(status=DONE, total_bytes=10_000_000, filepath="x.mp4"),
        dict(status=FAILED, error="HTTP Error 403: Forbidden " * 10),
        dict(status=CANCELLED),
    ]
    for n, state in enumerate(states):
        item = env.manager.add(yt(n), "A long title that will not fit into the panel at all " * 3)
        item.apply(state)
        model.changed(item.id)
    view = env.view
    view.hover_pos = view.visualRect(view.model().index(5, 0)).center()
    view.selectionModel().select(view.model().index(6, 0), view.selectionModel().SelectionFlag.Select)
    env.panel.set_theme(True, "Blue")
    view.refresh_animation()
    assert view._animation.isActive()  # starting / merging rows move
    image = view.viewport().grab().toImage()
    # the downloading row has a bar half filled with the accent colour
    rect = view.visualRect(view.model().index(1, 0))
    blue = [image.pixelColor(x, y) for y in range(rect.top(), rect.bottom()) for x in range(rect.left(), rect.center().x())]
    assert any(c.blue() > 200 and c.red() < 60 and c.green() < 60 for c in blue)
    env.panel.set_theme(False, "Green")
    assert env.view.delegate.colors.accent == QColor(accent_color("Green"))
    assert env.view.delegate.colors == RowColors.for_theme(False, "green")
    view.viewport().grab()
    for n in range(len(states)):
        model.item(n).status = DONE
    view.refresh_animation()
    assert not view._animation.isActive()


def test_start_button_starts_and_pauses_the_queue(env):
    assert not env.panel.start_button.isEnabled()
    env.fake.hold.add(yt(1))
    item = env.manager.add(yt(1), "one")
    assert env.panel.start_button.isEnabled()
    env.panel.start_button.click()
    wait_until(lambda: item.percent == 42.5)
    assert env.panel.start_button.text() == "Pause queue"
    env.panel.start_button.click()
    wait_until(lambda: item.status == PAUSED)
    assert env.panel.start_button.text() == "Start queue"
    env.fake.release(yt(1))
    env.panel.start_button.click()
    wait_until(lambda: item.status == DONE)


def test_retry_button_of_a_failed_row(env):
    env.manager.add(yt(1) + "&fail")
    item = env.manager.items()[0]
    env.manager.start()
    wait_until(lambda: item.status == FAILED)
    env.fake.hold.add(item.url)
    QTest.mouseClick(env.view.viewport(), Qt.LeftButton, Qt.NoModifier, button_center(env.view, 0, RETRY))
    wait_until(lambda: item.status == DOWNLOADING)


def test_footer_text_counts_and_clear_finished(env):
    panel = env.panel
    env.manager.add(yt(1), "one")
    env.manager.add(yt(2) + "&fail", "two")
    assert "2 items" in panel.queue_label.full_text() and "2 waiting" in panel.queue_label.full_text()
    assert not panel.clear_button.isEnabled() and not panel.stop_button.isEnabled()
    panel.start_button.click()
    wait_until(lambda: not env.manager.running)
    text = panel.queue_label.full_text()
    assert "1 done" in text and "1 failed" in text
    assert panel.overall_bar.text().startswith("2/2 · 100 %")
    assert panel.clear_button.isEnabled()
    panel.clear_button.click()
    assert [i.url for i in env.manager.items()] == [yt(2) + "&fail"]
    panel.clear_button.setEnabled(True)
    panel.clear_button.click()
    assert env.messages[-1] == "No finished items to remove"


def test_overall_text_has_bytes_left_and_eta(env):
    item = env.manager.add(yt(1), "one")
    item.total_bytes, item.downloaded_bytes = 2 * 1024 ** 3, 1024 ** 3
    env.manager.add(yt(2), "two").total_bytes = 1024 ** 3
    left, eta = env.manager.remaining()
    assert left == 2 * 1024 ** 3 and eta is None
    env.panel._refresh_footer()
    assert env.panel.overall_bar.text() == "0/2 · 0 % · 2.0 GB left"


def test_stop_button_returns_the_running_item_to_waiting(env):
    env.fake.hold.add(yt(1))
    item = env.manager.add(yt(1), "one")
    env.panel.start_button.click()
    wait_until(lambda: item.percent == 42.5)
    assert env.panel.stop_button.isEnabled()
    env.panel.stop_button.click()
    wait_until(lambda: item.status == WAITING)
    assert env.panel.start_button.text() == "Start queue"


def test_status_filter_shows_one_group_and_keeps_reorder_working(env):
    env.manager.add(yt(1), "one")
    env.manager.add(yt(2) + "&fail", "two")
    env.manager.add(yt(3), "three")
    env.panel.start_button.click()
    wait_until(lambda: not env.manager.running)
    env.manager.add(yt(4), "four")
    model = env.view.model()
    assert model.rowCount() == 4
    for mode, titles in (("done", ["one", "three"]), ("failed", ["two"]), ("active", ["four"])):
        env.panel.set_filter(mode)
        assert env.panel.filter_box.currentData() == mode
        assert [model.index(r, 0).data() for r in range(model.rowCount())] == titles
    env.panel.set_filter("done")
    env.panel._move_items([env.manager.items()[2].id], 0)  # "three" before "one"
    assert [i.title for i in env.manager.items()] == ["three", "one", "two", "four"]
    env.panel.set_filter("all")
    assert model.rowCount() == 4
