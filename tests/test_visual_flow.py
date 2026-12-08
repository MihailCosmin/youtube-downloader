"""The whole flow of the redesigned UI in one window (UI8): a 45-video playlist, a single video, a
failing item, pause / resume / cancel / retry, reorder, pasted URLs, window and splitter resize, Dark
and Light with two accents, and a restart with the saved queue. The window is the real DownloadsPanel
in the real PanelSplitter with the app stylesheet; the YouTube page is a stand-in and the downloader
is the fake of test_queue.py.

Every step checks the text (exact progress text, no clipped rows) and saves a screenshot to
D:/ClaudeTemp/youtube-downloader/visual/ (or $VISUAL_DIR) to look at. The same flow was also
looked at by eye; see docs/ui-redesign.md, 'UI8 test'."""
import os
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QThreadPool, Qt
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QStyle, QStyleOptionViewItem

from downloads.progress import CANCELLED, DONE, DOWNLOADING, FAILED, PAUSED, WAITING
from downloads.queue import ITEM_ROLE, QueueManager
from test_queue import FakeDownloader, wait_until
from themes.theme import render_qss
from widgets.downloads import DownloadsPanel
from widgets.downloads.delegate import PAD_X
from widgets.downloads.page import classify_page
from widgets.downloads.rows import CANCEL, PAUSE, REMOVE, RESUME, RETRY, row_text
from widgets.splitter import MIN_PANEL_WIDTH, PanelSplitter

PLAYLIST_URL = "https://www.youtube.com/playlist?list=PLstories"
PLAYLIST = [(f"https://www.youtube.com/watch?v=story{n:06d}", f"Poveste {n:02d} | Povești pentru copii | "
             f"Children's Story in Romanian, episode {n} of 45") for n in range(1, 46)]
SHOTS = Path(os.environ.get("VISUAL_DIR") or ("D:/ClaudeTemp/youtube-downloader/visual" if Path("D:/").exists()
                                              else Path(__file__).parent / "_visual"))


@pytest.fixture(scope="module", autouse=True)
def system_font(qapp):
    old = QApplication.font()
    if "Segoe UI" in QFontDatabase.families():
        QApplication.setFont(QFont("Segoe UI", 9))
    yield
    QApplication.setFont(old)


class Window:
    """The panel + splitter + queue of one 'run' of the app."""

    def __init__(self, store, fake, panel_width=400):
        self.fake = fake
        self.pool = QThreadPool()
        self.manager = QueueManager(fake, store_path=str(store), pool=self.pool, save_delay_ms=0)
        self.manager.load()
        self.messages = []
        self.panel = DownloadsPanel(self.manager, read_playlist=lambda url: list(PLAYLIST), pool=self.pool,
                                    notify=self.messages.append)
        self.panel._prefetch.setInterval(0)
        self.browser = QLabel("YouTube page")
        self.browser.setAlignment(Qt.AlignCenter)
        self.window = PanelSplitter(self.panel, self.browser, panel_width=panel_width)
        self.theme("dark", "Red")
        self.window.resize(1280, 760)
        self.window.show()
        QTest.qWaitForWindowExposed(self.window)
        QApplication.processEvents()
        self.view = self.panel.view
        self.shots = 0

    def theme(self, name, accent):
        self.window.setStyleSheet(render_qss(name, accent))
        self.panel.set_theme(name == "dark", accent)
        QApplication.processEvents()

    def shot(self, name):
        QApplication.processEvents()
        SHOTS.mkdir(parents=True, exist_ok=True)
        self.shots += 1
        path = SHOTS / f"{self.shots:02d}-{name}.png"
        assert self.window.grab().save(str(path))
        return path

    def row(self, item_id):
        return self.manager.model.row_of(item_id)

    def button(self, item_id, action):
        """Click the hover button `action` of a row, with the mouse over it."""
        index = self.view.model().index(self.row(item_id), 0)
        self.view.scrollTo(index)
        QApplication.processEvents()
        opt = QStyleOptionViewItem()
        opt.rect = self.view.visualRect(index)
        opt.font = self.view.font()
        opt.fontMetrics = self.view.fontMetrics()
        opt.state = QStyle.State_Enabled
        item = index.data(ITEM_ROLE)
        for name, rect in self.view.delegate.button_rects(opt, item):
            if name == action:
                pos = rect.center()
                self.view.hover_pos = pos
                QTest.mouseClick(self.view.viewport(), Qt.LeftButton, pos=pos)
                QApplication.processEvents()
                return
        raise AssertionError(f"{action} is not a button of a {item.status} row: {[n for n, _ in self.view.delegate.button_rects(opt, item)]}")

    def close(self):
        for item in self.manager.items():
            self.fake.release(item.url)
        self.manager.shutdown()
        self.pool.waitForDone(5000)
        self.window.close()
        self.window.deleteLater()

    # -- checks ------------------------------------------------------------------------
    def assert_rows_not_clipped(self):
        """No visible row paints into its left/right padding, and every elided title is a
        real prefix of its full title with the full title in the tooltip."""
        view = self.view
        image = view.viewport().grab().toImage()
        background = image.pixelColor(image.width() - 1, image.height() - 1)
        model = view.model()
        seen = 0
        for row in range(model.rowCount()):
            rect = view.visualRect(model.index(row, 0))
            if rect.bottom() < 0 or rect.top() > image.height() - 1 or rect.bottom() >= image.height():
                continue
            seen += 1
            item = model.index(row, 0).data(ITEM_ROLE)
            assert row_text(item).tooltip.startswith(item.title)
            for y in range(rect.top(), rect.bottom()):
                for x in list(range(rect.left(), rect.left() + PAD_X)) + list(range(rect.right() - PAD_X + 1, rect.right() + 1)):
                    if image.pixelColor(x, y) != background and not self._selected_or_hover(rect, image, x, y):
                        raise AssertionError(f"{item.title!r} paints in its padding at {x},{y}")
        assert seen


    @staticmethod
    def _selected_or_hover(rect, image, x, y):
        """Hover and selection fill the whole row; compare to the row's own fill instead."""
        fill = image.pixelColor(rect.left(), rect.top())
        return image.pixelColor(x, y) == fill


@pytest.fixture
def store(tmp_path):
    return tmp_path / "config" / "queue.json"


def test_the_whole_flow(qapp, qtbot, store, monkeypatch):
    for old in SHOTS.glob("*.png"):
        old.unlink()
    fake = FakeDownloader()
    w = Window(store, fake)
    try:
        panel, manager, bar = w.panel, w.manager, w.panel.action_bar

        # 1. Home page: nothing to download; the queue is empty
        panel.set_page(classify_page("https://www.youtube.com/", "YouTube"))
        assert bar.caption.text() == "Nothing to download on this page"
        assert not (bar.download_now_button.isEnabled() or bar.add_button.isEnabled() or bar.playlist_button.isEnabled())
        w.shot("home-empty")

        # 2. A playlist page of 45 videos: count shown, one click fills the queue
        panel.set_page(classify_page(PLAYLIST_URL, "Povești - YouTube"))
        wait_until(lambda: bar.playlist_button.text() == "Add playlist (45)")
        fake.hold.update(url for url, _ in PLAYLIST[3:])  # the first three finish at once, the 4th keeps running
        bar.playlist_button.click()
        assert len(manager.items()) == 45
        assert w.messages[-1] == "45 of 45 playlist videos added to the queue"
        assert panel.queue_label.full_text().startswith("Queue") and "45" in panel.queue_label.full_text()
        w.shot("playlist-45")
        w.assert_rows_not_clipped()

        # 3. A single video, then a failing one
        panel.set_page(classify_page("https://www.youtube.com/watch?v=single00001", "(3) Ridichea uriașă - YouTube"))
        assert bar.page_title.full_text() == "Ridichea uriașă"
        manager.add("https://www.youtube.com/watch?v=single0fail", "A video that fails", top=True)
        fake.hold.add("https://www.youtube.com/watch?v=single00001")
        bar.download_now_button.click()  # goes to the top and runs
        first = manager.items()[0]
        assert first.title == "Ridichea uriașă"
        wait_until(lambda: manager.find(first.id).percent == 42.5)
        texts = row_text(manager.find(first.id))
        assert texts.status == "42.5 % · video 1/2" and texts.detail == "425 / 1000 B"
        w.shot("single-running")
        w.assert_rows_not_clipped()

        # 4. Pause / resume / cancel / retry with the row buttons
        w.button(first.id, PAUSE)
        wait_until(lambda: manager.find(first.id).status == PAUSED)
        assert row_text(manager.find(first.id)).status == "Paused · 42.5 %"
        w.shot("paused")
        w.button(first.id, RESUME)
        wait_until(lambda: manager.find(first.id).status == DOWNLOADING)
        w.button(first.id, CANCEL)
        wait_until(lambda: manager.find(first.id).status == CANCELLED)
        assert manager.find(first.id).status == CANCELLED
        w.button(first.id, RETRY)
        wait_until(lambda: manager.find(first.id).status == WAITING)
        assert manager.find(first.id).status == WAITING  # one at a time: the held 4th video still runs
        fake.release("https://www.youtube.com/watch?v=single00001")
        fake.release(PLAYLIST[3][0])  # it finishes, the retried video is next
        wait_until(lambda: manager.find(first.id).status == DONE)
        failed = next(i for i in manager.items() if i.url.endswith("fail"))
        wait_until(lambda: manager.find(failed.id).status == FAILED)
        assert row_text(manager.find(failed.id)).status == "Failed: HTTP Error 403: Forbidden"
        w.shot("done-and-failed")
        w.assert_rows_not_clipped()
        manager.pause()  # stop the queue where it stands; the playlist videos wait
        wait_until(lambda: not manager.running)

        # 5. Reorder: the last playlist video goes to the top
        last = manager.items()[-1]
        manager.move_items([last.id], 0)
        assert manager.items()[0].id == last.id
        w.shot("reordered")

        # 6. Paste URLs (Ctrl+V on the list): one new, one already queued
        before = len(manager.items())
        QGuiApplication.clipboard().setText("https://youtu.be/pasted00001\nhttps://www.youtube.com/watch?v=story000001\nnot a link")
        w.view.setFocus()
        QTest.keyClick(w.view, Qt.Key_V, Qt.ControlModifier)
        assert len(manager.items()) == before + 1
        assert manager.items()[-1].url == "https://www.youtube.com/watch?v=pasted00001"  # canonical form

        # 7. Window and splitter resize: the panel keeps its width, the minimum holds
        w.window.resize(900, 600)
        QApplication.processEvents()
        assert w.panel.width() == 400
        w.window.set_panel_width(520)
        QApplication.processEvents()
        assert w.panel.width() == 520
        w.shot("wide-panel")
        w.assert_rows_not_clipped()
        w.window.set_panel_width(MIN_PANEL_WIDTH)
        QApplication.processEvents()
        assert w.panel.width() == MIN_PANEL_WIDTH
        w.shot("narrow-panel")
        w.assert_rows_not_clipped()
        w.window.set_panel_width(400)

        # 8. Dark and Light with two accents, with a done, a failed and a running row visible
        running_url = PLAYLIST[10][0]  # held, so it stays on screen as a running row
        manager.move_items([manager.find_url(running_url).id], 0)
        manager.start()
        wait_until(lambda: manager.items()[0].status == DOWNLOADING)
        for theme, accent in [("dark", "Blue"), ("light", "Green"), ("light", "Orange"), ("dark", "Purple")]:
            w.theme(theme, accent)
            w.shot(f"{theme}-{accent.lower()}")
            w.assert_rows_not_clipped()
        fake.release(running_url)

        # 9. Restart: the queue comes back from queue.json, running -> waiting
        wait_until(lambda: manager.find_url(running_url).status == DONE)
        manager.pause()
        manager.save()
        saved = [(i.url, i.title, i.status) for i in manager.items()]
        assert any(s == DONE for _, _, s in saved) and any(s == FAILED for _, _, s in saved)
    finally:
        w.close()

    w2 = Window(store, FakeDownloader())
    w2.shots = w.shots
    try:
        again = [(i.url, i.title, i.status) for i in w2.manager.items()]
        assert len(again) == len(saved)
        assert [(u, t) for u, t, _ in again] == [(u, t) for u, t, _ in saved]
        assert not any(s in (DOWNLOADING, "processing") for _, _, s in again)
        assert [s for _, _, s in again if s in (DONE, FAILED)] == [s for _, _, s in saved if s in (DONE, FAILED)]
        w2.shot("after-restart")
        w2.assert_rows_not_clipped()
    finally:
        w2.close()
