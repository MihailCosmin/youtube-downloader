"""DownloadsPanel: the left panel of the app (docs/ui-redesign.md, 'Target layout').

Action bar (what the browser shows and the actions that fit it), the queue as a QueueView
with the QueueDelegate rows (filtered by status), and the footer: overall progress bar with
text, Start / Pause, Stop and Clear finished. Everything goes through the QueueManager.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys

from PySide6.QtCore import QThreadPool, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QMenu, QProgressBar, QPushButton, QVBoxLayout

from downloads.progress import (CANCELLED, DONE, FAILED, PAUSED, format_bytes, format_duration)
from downloads.queue import QueueManager
from utils.thread import Worker
from widgets.downloads.action_bar import ActionBar
from widgets.downloads.delegate import RowColors
from widgets.downloads.filter import FILTERS, StatusFilterModel
from widgets.downloads.page import BLANK, PLAYLIST, PageInfo, classify_page, urls_from_text
from widgets.downloads.rows import (CANCEL, COPY_URL, DOWNLOAD_NOW, MOVE_DOWN, MOVE_UP, OPEN_FILE, OPEN_FOLDER,
                                    OPEN_PAGE, PAUSE, REMOVE, RESUME, RETRY, action_label, menu_actions)
from widgets.downloads.view import QueueView

log = logging.getLogger("ytdl.panel")

PASTE = "paste"


class DownloadsPanel(QFrame):
    """read_playlist(url) -> [(video url, title)] reads a playlist (on the pool); notify(text)
    shows a short message; open_page(url) opens a video page in the app's browser."""

    PREFETCH_MS = 600  # a playlist page is read this long after it opened, for the count

    def __init__(self, manager: QueueManager, read_playlist=None, pool: QThreadPool | None = None,
                 notify=None, open_page=None, parent=None):
        super().__init__(parent)
        self.setObjectName("downloads_panel")
        self.manager = manager
        self._read_playlist = read_playlist
        self._pool = pool or QThreadPool.globalInstance()
        self._notify = notify or (lambda text: None)
        self._open_page = open_page
        self._dark = True
        self._accent = "red"
        self.browser = None
        self.page = PageInfo(BLANK)
        self._playlists: dict[str, list] = {}  # playlist id -> entries read
        self._readers: dict[str, Worker] = {}  # playlist id -> reader running
        self._add_when_read: set[str] = set()  # playlist ids to add once they are read
        self._prefetch = QTimer(self)
        self._prefetch.setSingleShot(True)
        self._prefetch.setInterval(self.PREFETCH_MS)
        self._prefetch.timeout.connect(self._prefetch_playlist)

        self.action_bar = ActionBar()
        self.queue_label = QLabel("Queue")
        self.queue_label.setObjectName("queue_label")
        self.filter_box = QComboBox()
        self.filter_box.setObjectName("queue_filter")
        for key, label in FILTERS:
            self.filter_box.addItem(label, key)
        self.filter_box.setToolTip("Show only the items with this status")
        self.proxy = StatusFilterModel(self)
        self.proxy.setSourceModel(manager.model)
        self.view = QueueView()
        self.view.setModel(self.proxy)
        self.overall_bar = QProgressBar()
        self.overall_bar.setObjectName("overall_bar")
        self.overall_bar.setRange(0, 100)
        self.overall_bar.setTextVisible(True)
        self.start_button = QPushButton("Start queue")
        self.start_button.setObjectName("start_queue_button")
        self.start_button.setMinimumHeight(28)
        self.stop_button = QPushButton("Stop")
        self.stop_button.setObjectName("stop_queue_button")
        self.stop_button.setMinimumHeight(28)
        self.stop_button.setToolTip("Stop the queue; the running item goes back to waiting")
        self.clear_button = QPushButton("Clear finished")
        self.clear_button.setObjectName("clear_finished_button")
        self.clear_button.setMinimumHeight(28)
        self.clear_button.setToolTip("Remove the finished items from the queue (files stay)")

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)
        header.addWidget(self.queue_label, 1)
        header.addWidget(self.filter_box)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(6, 0, 6, 0)
        buttons.setSpacing(6)
        buttons.addWidget(self.start_button, 1)
        buttons.addWidget(self.stop_button)
        buttons.addWidget(self.clear_button)
        footer = QVBoxLayout()
        footer.setContentsMargins(6, 0, 6, 0)
        footer.setSpacing(6)
        footer.addWidget(self.overall_bar)
        footer.addLayout(buttons)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 6)
        layout.setSpacing(6)
        layout.addWidget(self.action_bar)
        layout.addLayout(header)
        layout.addWidget(self.view, 1)
        layout.addLayout(footer)

        self.action_bar.download_now_button.clicked.connect(self.download_page_video)
        self.action_bar.add_button.clicked.connect(self.add_page_video)
        self.action_bar.playlist_button.clicked.connect(self.add_page_playlist)
        self.view.delegate.action_clicked.connect(lambda action, item_id: self.run_action(action, [item_id]))
        self.view.remove_requested.connect(lambda ids: self.run_action(REMOVE, ids))
        self.view.paste_requested.connect(self.paste)
        self.view.move_requested.connect(self._move_items)
        self.view.text_dropped.connect(self.add_text)
        self.view.customContextMenuRequested.connect(self._context_menu)
        self.view.doubleClicked.connect(self._double_clicked)
        self.start_button.clicked.connect(self.toggle_queue)
        self.stop_button.clicked.connect(self.stop_queue)
        self.clear_button.clicked.connect(self.clear_finished)
        self.filter_box.currentIndexChanged.connect(lambda index: self.set_filter(self.filter_box.itemData(index)))
        manager.status_changed.connect(self._status_changed)
        manager.item_progress.connect(self._progress)
        manager.running_changed.connect(lambda running: self._refresh_footer())
        self.proxy.rowsInserted.connect(self._queue_changed)
        self.proxy.rowsRemoved.connect(self._queue_changed)
        self.proxy.modelReset.connect(self._queue_changed)
        manager.queue_finished.connect(self._queue_finished)
        model = manager.model
        for signal in (model.rowsInserted, model.rowsRemoved, model.rowsMoved, model.modelReset):
            signal.connect(self._queue_changed)
        self._queue_changed()

    # -- browser page and action bar ---------------------------------------------------
    def attach_browser(self, browser) -> None:
        """Follow a QWebEngineView: the action bar shows its page."""
        self.browser = browser
        browser.urlChanged.connect(lambda url: self._page_changed())
        browser.titleChanged.connect(lambda title: self._page_changed())
        self._page_changed()

    def _page_changed(self) -> None:
        if self.browser is not None:
            self.set_page(classify_page(self.browser.url().toString(), self.browser.title()))

    def set_page(self, page: PageInfo) -> None:
        self.page = page
        self._refresh_action_bar()
        if page.has_playlist and page.playlist_id not in self._playlists and self._read_playlist is not None:
            self._prefetch.start()
        else:
            self._prefetch.stop()

    def _refresh_action_bar(self) -> None:
        page = self.page
        queued = page.has_video and self.manager.find_url(page.video_url) is not None
        entries = self._playlists.get(page.playlist_id) if page.has_playlist else None
        self.action_bar.set_page(page, queued=queued, playlist_count=None if entries is None else len(entries),
                                 reading_playlist=page.playlist_id in self._add_when_read)

    def download_page_video(self) -> None:
        """'Download now': the video of the page goes to the top of the queue and starts."""
        if not self.page.has_video:
            self._notify("Please open a video")
            return
        item = self.manager.download_now(self.page.video_url, self.page.title)
        self.view.select_id(item.id)

    def add_page_video(self) -> None:
        if not self.page.has_video:
            self._notify("Please open a video")
            return
        item = self.manager.add(self.page.video_url, self.page.title)
        if item is None:
            self._notify("Already in the queue")
        else:
            self.view.scrollToBottom()

    def add_page_playlist(self) -> None:
        if not self.page.has_playlist:
            self._notify("Please open a playlist")
            return
        self.add_playlist(self.page.playlist_id, self.page.playlist_url)

    # -- playlists ---------------------------------------------------------------------
    def add_playlist(self, playlist_id: str, url: str) -> None:
        """Add the videos of a playlist: at once when it was read already, else once it is."""
        entries = self._playlists.get(playlist_id)
        if entries is not None:
            self._add_entries(entries)
            return
        if self._read_playlist is None:
            self._notify("Playlists cannot be read")
            return
        self._add_when_read.add(playlist_id)
        self._read(playlist_id, url)
        self._refresh_action_bar()

    def _read(self, playlist_id: str, url: str) -> None:
        if playlist_id in self._readers:
            return
        worker = Worker(self._read_playlist, url)
        worker.signals.result.connect(lambda entries, pid=playlist_id: self._playlist_read(pid, entries))
        worker.signals.error.connect(lambda error, pid=playlist_id: self._playlist_failed(pid, error))
        self._readers[playlist_id] = worker
        self._pool.start(worker)

    def _prefetch_playlist(self) -> None:
        page = self.page
        if page.has_playlist and page.playlist_id not in self._playlists:
            self._read(page.playlist_id, page.playlist_url)

    def _playlist_read(self, playlist_id: str, entries) -> None:
        self._readers.pop(playlist_id, None)
        entries = list(entries or [])
        self._playlists[playlist_id] = entries
        if playlist_id in self._add_when_read:
            self._add_when_read.discard(playlist_id)
            self._add_entries(entries)
        self._refresh_action_bar()

    def _playlist_failed(self, playlist_id: str, error) -> None:
        self._readers.pop(playlist_id, None)
        log.warning("playlist %s could not be read: %s", playlist_id, error[1] if isinstance(error, tuple) else error)
        if playlist_id in self._add_when_read:
            self._add_when_read.discard(playlist_id)
            self._notify("The playlist could not be read (see the log)")
        self._refresh_action_bar()

    def _add_entries(self, entries) -> None:
        added = self.manager.add_entries(entries)
        self._notify(f"{added} of {len(entries)} playlist videos added to the queue")

    # -- pasted and dropped links ------------------------------------------------------
    def paste(self) -> None:
        self.add_text(QGuiApplication.clipboard().text())

    def add_text(self, text: str) -> None:
        """Add the YouTube links of a text: videos at the end of the queue, playlists (links
        without a video) with all their videos."""
        urls = urls_from_text(text)
        if not urls:
            self._notify("No YouTube link to add")
            return
        added = already = 0
        for url in urls:
            page = classify_page(url)
            if page.kind == PLAYLIST:
                self.add_playlist(page.playlist_id, url)
            elif self.manager.add(page.video_url or url) is None:
                already += 1
            else:
                added += 1
        if already and not added:
            self._notify("Already in the queue")
        elif added > 1 or already:
            self._notify(f"{added} added to the queue" + (f", {already} were in it already" if already else ""))

    # -- row actions -------------------------------------------------------------------
    def run_action(self, action: str, item_ids: list[str]) -> None:
        manager = self.manager
        items = [item for item in (manager.find(i) for i in item_ids) if item is not None]
        if not items:
            return
        if action == COPY_URL:
            QGuiApplication.clipboard().setText("\n".join(item.url for item in items))
            return
        if action == OPEN_FILE:
            self.open_file(items[0].filepath)
            return
        if action == OPEN_FOLDER:
            self.show_in_folder(items[0].filepath)
            return
        if action == OPEN_PAGE:
            if self._open_page is not None:
                self._open_page(items[0].url)
            return
        if action == MOVE_DOWN:
            items = list(reversed(items))  # the lowest first, so the rows keep their order
        for item in items:
            if action == PAUSE:
                manager.pause_item(item.id)
            elif action == CANCEL:
                manager.cancel_item(item.id)
            elif action in (RESUME, RETRY):
                manager.retry(item.id)
            elif action == DOWNLOAD_NOW:
                manager.download_now(item.url, item.title)
            elif action == MOVE_UP:
                manager.move_up(item.id)
            elif action == MOVE_DOWN:
                manager.move_down(item.id)
            elif action == REMOVE:
                manager.remove(item.id)

    def open_file(self, path: str) -> None:
        if not path or not os.path.isfile(path):
            self._notify("The file is not there any more")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def show_in_folder(self, path: str) -> None:
        if path and os.path.isfile(path) and sys.platform == "win32":
            subprocess.Popen(["explorer", f"/select,{os.path.normpath(path)}"])  # noqa: S603,S607
            return
        folder = path if path and os.path.isdir(path) else os.path.dirname(path or "")
        if not folder or not os.path.isdir(folder):
            self._notify("The folder is not there any more")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def _double_clicked(self, index) -> None:
        item = self.manager.model.item(index.row()) if index.isValid() else None
        if item is not None and item.status == DONE and item.filepath:
            self.open_file(item.filepath)

    def _context_menu(self, pos) -> None:
        view = self.view
        index = view.indexAt(pos)
        if index.isValid() and not view.selectionModel().isSelected(index):
            view.setCurrentIndex(index)
        ids = view.selected_ids() if index.isValid() else []
        menu = self.make_menu()
        handlers = {}
        if len(ids) == 1:
            item = self.manager.find(ids[0])
            row = self.manager.model.row_of(item.id)
            for action in menu_actions(item):
                if action is None:
                    menu.addSeparator()
                    continue
                entry = menu.addAction(action_label(action, item))
                if (action == MOVE_UP and row == 0) or (action == MOVE_DOWN and row == self.manager.model.rowCount() - 1):
                    entry.setEnabled(False)
                handlers[entry] = action
        elif ids:
            items = [self.manager.find(i) for i in ids]
            if any(i.status in (FAILED, CANCELLED, PAUSED) for i in items):
                handlers[menu.addAction("Retry")] = RETRY
            handlers[menu.addAction(f"Remove {len(ids)} items")] = REMOVE
            handlers[menu.addAction(f"Copy {len(ids)} URLs")] = COPY_URL
        if ids:
            menu.addSeparator()
        handlers[menu.addAction("Paste URL(s)")] = PASTE
        chosen = self._exec_menu(menu, view.viewport().mapToGlobal(pos))
        action = handlers.get(chosen)
        if action == PASTE:
            self.paste()
        elif action is not None:
            self.run_action(action, ids)

    @staticmethod
    def _exec_menu(menu: QMenu, global_pos):
        return menu.exec(global_pos)  # replaced in the tests

    def make_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setObjectName("queue_menu")
        # QMenu is a top-level window and does not get the window's stylesheet
        if self._dark:
            bg, fg = "rgb(38, 38, 38)", "white"
        else:
            bg, fg = "rgb(255, 255, 255)", "black"
        menu.setStyleSheet(
            f"QMenu {{background-color: {bg}; border: 1px solid {bg}; color: {fg}; padding: 5px;}}"
            f"QMenu::item {{background-color: {bg}; color: {fg}; padding: 4px 20px;}}"
            f"QMenu::item:selected {{color: {self._accent};}}"
            f"QMenu::item:disabled {{color: grey;}}"
            f"QMenu::separator {{height: 1px; background: grey; margin: 4px 8px;}}")
        return menu

    # -- queue state -------------------------------------------------------------------
    def set_filter(self, mode: str) -> None:
        """Show only the items of one status group ('all', 'active', 'failed', 'done')."""
        self.proxy.set_mode(mode)
        index = self.filter_box.findData(self.proxy.mode)
        if index != self.filter_box.currentIndex():
            self.filter_box.setCurrentIndex(index)
        self._queue_changed()

    def _move_items(self, item_ids, proxy_row: int) -> None:
        self.manager.move_items(item_ids, self.proxy.source_row_before(proxy_row))

    def stop_queue(self) -> None:
        self.manager.stop()
        self._refresh_footer()

    def clear_finished(self) -> None:
        removed = self.manager.clear_finished()
        self._notify(f"{removed} finished removed from the queue" if removed else "No finished items to remove")

    def toggle_queue(self) -> None:
        """Start the queue; while it runs, pause it."""
        manager = self.manager
        if manager.running:
            manager.pause()
        elif not manager.items():
            self._notify("Queue is empty")
        elif not manager.start():
            self._notify("Everything in the queue is already downloaded")
        self._refresh_footer()

    def _status_changed(self, item_id: str, status: str) -> None:
        row = self.manager.model.row_of(item_id)
        index = self.proxy.mapFromSource(self.manager.model.index(row)) if row >= 0 else None
        if index is not None and index.isValid():
            self.view.delegate.sizeHintChanged.emit(index)
        self.view.refresh_animation()
        self._refresh_footer()

    def _progress(self, item_id: str, state: dict) -> None:
        self.view.refresh_animation()
        self._refresh_footer()

    def _queue_changed(self, *args) -> None:
        self._refresh_footer()
        self._refresh_action_bar()
        self.view.refresh_animation()

    def _refresh_footer(self) -> None:
        counts = self.manager.counts()
        if counts["total"]:
            running = counts["downloading"] + counts["processing"]
            parts = [f"{counts['total']} items"]
            for number, word in ((counts["done"], "done"), (counts["failed"], "failed"),
                                 (running, "running"), (counts["waiting"], "waiting"), (counts["paused"], "paused")):
                if number:
                    parts.append(f"{number} {word}")
            self.queue_label.setText("Queue  " + " · ".join(parts))
        else:
            self.queue_label.setText("Queue is empty")
        finished, total, percent = self.manager.overall_progress()
        self.overall_bar.setValue(int(percent))
        text = f"{finished}/{total} · {percent:.0f} %" if total else "Nothing to download"
        if total and finished < total:
            left, eta = self.manager.remaining()
            if left:
                text += f" · {format_bytes(left)} left"
            if eta is not None and self.manager.running:
                text += f" · {format_duration(eta)}"
        self.overall_bar.setFormat(text)
        running = self.manager.running
        counts = self.manager.counts()
        self.start_button.setText("Pause queue" if running else "Start queue")
        self.start_button.setEnabled(bool(total) or running)
        self.stop_button.setEnabled(running or self.manager.current_id is not None)
        self.clear_button.setEnabled(bool(counts["done"]))

    def _queue_finished(self, done: int, failed: int) -> None:
        self._refresh_footer()
        if done + failed > 1 or failed:
            self._notify(f"Queue finished: {done} done, {failed} failed" if failed else f"Queue finished: {done} done")

    # -- theme -------------------------------------------------------------------------
    def set_theme(self, dark: bool, accent: str) -> None:
        self._dark = bool(dark)
        self._accent = (accent or "red").lower()
        self.view.delegate.colors = RowColors.for_theme(self._dark, self._accent)
        self.view.viewport().update()
