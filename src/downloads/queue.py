"""Download queue (docs/ui-redesign.md): QueueModel holds the DownloadItems, QueueManager
runs them one at a time on a thread pool and saves the queue to queue.json.

Statuses of an item and what moves it:
  waiting      -> downloading       the queue picks the first waiting item
  downloading  -> processing        yt-dlp postprocessing (merging, converting)
  downloading  -> done / failed     the download ended
  downloading  -> paused            pause() or pause_item(): cancelled, the .part file stays
  downloading  -> cancelled         cancel_item(): skipped until retry()
  downloading  -> waiting           stop(), or download_now() of another video
  paused / cancelled / failed / done -> waiting   resume(), retry()
start() also turns paused items back into waiting; cancelled and failed items wait for
retry(). Removing an item never deletes a downloaded file.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import uuid
from urllib.parse import parse_qs, urlparse

from PySide6.QtCore import (QAbstractListModel, QMimeData, QModelIndex, QObject, QRunnable,
                            QThreadPool, QTimer, Qt, Signal)

from downloads.progress import (CANCELLED, DONE, DOWNLOADING, FAILED, PAUSED, PROCESSING,
                                WAITING, DownloadItem, short_error)

log = logging.getLogger("ytdl.queue")

QUEUE_VERSION = 1
REMOVED = "removed"  # cancel reason of an item taken out of the queue while it runs
ACTIVE = (DOWNLOADING, PROCESSING)
RESETTABLE = (PAUSED, CANCELLED, FAILED, DONE)

_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def video_key(url: str) -> str:
    """Key that finds the same video under different URLs: 'yt:<video id>' for YouTube
    watch, youtu.be, shorts, embed and live links; the URL itself otherwise."""
    url = (url or "").strip()
    try:
        parsed = urlparse(url)
    except ValueError:
        return url
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host.startswith("m."):
        host = host[2:]
    candidate = ""
    if host in ("youtube.com", "music.youtube.com", "youtube-nocookie.com"):
        if parsed.path == "/watch":
            candidate = (parse_qs(parsed.query).get("v") or [""])[0]
        else:
            parts = [p for p in parsed.path.split("/") if p]
            if len(parts) >= 2 and parts[0] in ("shorts", "embed", "live", "v"):
                candidate = parts[1]
    elif host == "youtu.be":
        candidate = parsed.path.strip("/").split("/")[0]
    return f"yt:{candidate}" if _VIDEO_ID.match(candidate or "") else url


def clean_page_title(title: str) -> str:
    """'(3) Some video - YouTube' -> 'Some video'."""
    title = re.sub(r"^\(\d+\+?\)\s*", "", (title or "").strip())
    title = re.sub(r"\s*-\s*YouTube$", "", title)
    return title.strip()


def _reset_progress(item: DownloadItem, status: str = WAITING) -> None:
    item.status = status
    item.stage = ""
    item.speed = None
    item.eta = None
    if status == WAITING:
        item.error = ""
        if item.percent is not None and item.percent >= 100:
            item.percent = None


# -- persistence -----------------------------------------------------------------------
def save_items(path: str, items: list[DownloadItem]) -> None:
    """Write the queue to path (atomically: a temporary file, then replace)."""
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    data = {"version": QUEUE_VERSION, "items": [item.to_dict() for item in items]}
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def load_items(path: str) -> list[DownloadItem]:
    """Read a saved queue. Items that were downloading come back as waiting. A file that
    cannot be read is kept as <path>.bad and the queue starts empty."""
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        raw = data.get("items") if isinstance(data, dict) else data
        items = []
        for entry in raw or []:
            if not isinstance(entry, dict) or not entry.get("url"):
                continue
            entry = dict(entry)
            entry.setdefault("id", uuid.uuid4().hex)
            items.append(DownloadItem.from_dict(entry))
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        log.warning("queue file %s cannot be read (%s); kept as %s.bad", path, exc, path)
        try:
            os.replace(path, f"{path}.bad")
        except OSError:
            pass
        return []
    for item in items:
        if item.status in ACTIVE:
            _reset_progress(item, WAITING)
        elif item.status not in (WAITING, PAUSED, DONE, FAILED, CANCELLED):
            _reset_progress(item, WAITING)
    return items


# -- model -----------------------------------------------------------------------------
ITEM_ROLE = Qt.UserRole
ID_MIME = "application/x-ytdl-queue-ids"  # dragged rows: item ids, one per line
FIELD_ROLES = {name: int(Qt.UserRole) + 1 + i for i, name in enumerate(DownloadItem.__dataclass_fields__)}


class QueueModel(QAbstractListModel):
    """The queue as a list model: DisplayRole is the title (or the URL), ToolTipRole title
    and URL, ITEM_ROLE the DownloadItem, and FIELD_ROLES one role per DownloadItem field
    (role names are the field names)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: list[DownloadItem] = []

    # -- Qt interface ------------------------------------------------------------------
    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._items)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._items):
            return None
        item = self._items[index.row()]
        if role == Qt.DisplayRole:
            return item.title or item.url
        if role == Qt.ToolTipRole:
            return f"{item.title}\n{item.url}" if item.title else item.url
        if role == ITEM_ROLE:
            return item
        for name, field_role in FIELD_ROLES.items():
            if role == field_role:
                return getattr(item, name)
        return None

    def roleNames(self):
        names = {int(Qt.DisplayRole): b"display", int(Qt.ToolTipRole): b"toolTip", int(ITEM_ROLE): b"item"}
        names.update({role: name.encode() for name, role in FIELD_ROLES.items()})
        return names

    def flags(self, index):
        if not index.isValid():
            return Qt.ItemIsDropEnabled  # drops land between rows, never on one
        return Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled

    # -- drag and drop (reorder inside the view; the view does the move, see QueueView) --
    def supportedDropActions(self):
        return Qt.MoveAction

    def supportedDragActions(self):
        return Qt.MoveAction

    def mimeTypes(self):
        return [ID_MIME]

    def mimeData(self, indexes):
        rows = sorted({i.row() for i in indexes if i.isValid()})
        data = QMimeData()
        data.setData(ID_MIME, "\n".join(self._items[r].id for r in rows).encode())
        return data

    def dropMimeData(self, data, action, row, column, parent):
        return False  # QueueView.dropEvent moves the items through the QueueManager

    # -- access ------------------------------------------------------------------------
    def items(self) -> list[DownloadItem]:
        return list(self._items)

    def item(self, row: int) -> DownloadItem:
        return self._items[row]

    def row_of(self, item_id: str) -> int:
        for row, item in enumerate(self._items):
            if item.id == item_id:
                return row
        return -1

    def find(self, item_id: str) -> DownloadItem | None:
        row = self.row_of(item_id)
        return None if row < 0 else self._items[row]

    def find_key(self, key: str) -> DownloadItem | None:
        for item in self._items:
            if video_key(item.url) == key:
                return item
        return None

    # -- changes -----------------------------------------------------------------------
    def set_items(self, items: list[DownloadItem]) -> None:
        self.beginResetModel()
        self._items = list(items)
        self.endResetModel()

    def insert(self, row: int, item: DownloadItem) -> None:
        row = max(0, min(row, len(self._items)))
        self.beginInsertRows(QModelIndex(), row, row)
        self._items.insert(row, item)
        self.endInsertRows()

    def append(self, item: DownloadItem) -> None:
        self.insert(len(self._items), item)

    def remove(self, item_id: str) -> DownloadItem | None:
        row = self.row_of(item_id)
        if row < 0:
            return None
        self.beginRemoveRows(QModelIndex(), row, row)
        item = self._items.pop(row)
        self.endRemoveRows()
        return item

    def move(self, item_id: str, to_row: int) -> bool:
        """Put an item at to_row (clamped); False when nothing moved."""
        row = self.row_of(item_id)
        if row < 0:
            return False
        to_row = max(0, min(to_row, len(self._items) - 1))
        if to_row == row:
            return False
        # Qt wants the row the item lands before, counted in the list before the move
        destination = to_row + 1 if to_row > row else to_row
        if not self.beginMoveRows(QModelIndex(), row, row, QModelIndex(), destination):
            return False
        self._items.insert(to_row, self._items.pop(row))
        self.endMoveRows()
        return True

    def changed(self, item_id: str) -> None:
        row = self.row_of(item_id)
        if row >= 0:
            index = self.index(row)
            self.dataChanged.emit(index, index, [])

    def update(self, item_id: str, state: dict) -> DownloadItem | None:
        item = self.find(item_id)
        if item is not None:
            item.apply(state)
            self.changed(item_id)
        return item


# -- runner ----------------------------------------------------------------------------
class _RunnerSignals(QObject):
    progress = Signal(str, object)  # (item id, state dict)
    finished = Signal(str, str, object)  # (item id, 'done' | 'failed' | 'cancelled', state or error)


class _ItemRunner(QRunnable):
    """Runs download(url, callback, item_id=, cancel_event=) for one item on a pool thread."""

    def __init__(self, download, item: DownloadItem, cancel_event: threading.Event, signals: _RunnerSignals):
        super().__init__()
        self.setAutoDelete(True)
        self.download = download
        self.item_id = item.id
        self.url = item.url
        self.cancel_event = cancel_event
        self.signals = signals

    def run(self):
        from yt_dlp.utils import DownloadCancelled
        try:
            state = self.download(self.url, self.signals.progress.emit, item_id=self.item_id,
                                  cancel_event=self.cancel_event)
        except DownloadCancelled:
            self.signals.finished.emit(self.item_id, CANCELLED, None)
        except Exception as exc:  # noqa: BLE001 - every failure ends the item, the queue goes on
            if self.cancel_event.is_set():
                self.signals.finished.emit(self.item_id, CANCELLED, None)
            else:
                log.exception("queue item failed: %s", self.url)
                self.signals.finished.emit(self.item_id, FAILED, short_error(exc))
        else:
            self.signals.finished.emit(self.item_id, DONE, state if isinstance(state, dict) else {})


# -- manager ---------------------------------------------------------------------------
class QueueManager(QObject):
    """Owns the queue (a QueueModel) and downloads its items one at a time.

    download is YoutubeDLP.download_video or a function with the same signature;
    prepare() is called on the GUI thread before each item (to pass the settings on).
    store_path is the queue.json file (None: not saved). Lives on the GUI thread.
    """

    item_progress = Signal(str, object)  # (item id, state) of the running item
    status_changed = Signal(str, str)  # (item id, new status)
    running_changed = Signal(bool)
    queue_finished = Signal(int, int)  # (done, failed) since start()

    def __init__(self, download, prepare=None, store_path: str | None = None, pool: QThreadPool | None = None,
                 save_delay_ms: int = 300, parent=None):
        super().__init__(parent)
        self.model = QueueModel(self)
        self._download = download
        self._prepare = prepare
        self.store_path = store_path
        self._pool = pool or QThreadPool.globalInstance()
        self._running = False
        self._current: str | None = None
        self._cancel_event: threading.Event | None = None
        self._cancel_reason: dict[str, str] = {}
        self._run_done = 0
        self._run_failed = 0
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(save_delay_ms)
        self._save_timer.timeout.connect(self.save)

    # -- state -------------------------------------------------------------------------
    @property
    def running(self) -> bool:
        return self._running

    @property
    def current_id(self) -> str | None:
        return self._current

    def items(self) -> list[DownloadItem]:
        return self.model.items()

    def find(self, item_id: str) -> DownloadItem | None:
        return self.model.find(item_id)

    def find_url(self, url: str) -> DownloadItem | None:
        return self.model.find_key(video_key(url))

    def counts(self) -> dict:
        result = {status: 0 for status in (WAITING, DOWNLOADING, PROCESSING, PAUSED, DONE, FAILED, CANCELLED)}
        for item in self.model.items():
            result[item.status] = result.get(item.status, 0) + 1
        result["total"] = len(self.model.items())
        return result

    def overall_progress(self) -> tuple[int, int, float]:
        """(finished items, items, percent) over the items that are not cancelled; done and
        failed count as finished, the running item with its own percent."""
        items = [i for i in self.model.items() if i.status != CANCELLED]
        if not items:
            return 0, 0, 0.0
        finished = sum(1 for i in items if i.status in (DONE, FAILED))
        partial = sum((i.percent or 0.0) for i in items if i.status in ACTIVE)
        return finished, len(items), round((finished * 100 + partial) / len(items), 1)

    def remaining(self) -> tuple[int, float | None]:
        """(bytes left over the items still to download whose size is known, seconds left at
        the speed of the running item or None when that is unknown)."""
        left = 0
        for item in self.model.items():
            if item.status in (WAITING, PAUSED, DOWNLOADING, PROCESSING) and item.total_bytes:
                left += max(0, item.total_bytes - (item.downloaded_bytes or 0))
        current = self.find(self._current) if self._current else None
        speed = current.speed if current is not None else None
        return left, (left / speed if speed and left else None)

    # -- adding ------------------------------------------------------------------------
    def add(self, url: str, title: str = "", top: bool = False) -> DownloadItem | None:
        """Add a video at the end (or the top); None when it is already in the queue."""
        url = (url or "").strip()
        if not url or self.find_url(url) is not None:
            return None
        item = DownloadItem(id=uuid.uuid4().hex, url=url, title=title or "")
        if top:
            self.model.insert(0, item)
        else:
            self.model.append(item)
        log.info("queued %s (%s)", url, title)
        self._schedule_save()
        if self._running:
            self._next()
        return item

    def add_entries(self, entries) -> int:
        """Add (url, title) pairs, skipping videos already queued; returns how many were added."""
        added = 0
        for url, title in entries:
            if self.add(url, title) is not None:
                added += 1
        return added

    def download_now(self, url: str, title: str = "") -> DownloadItem:
        """Put the video at the top of the queue and start it at once; a download that is
        running is interrupted (its .part file stays) and continues after this one."""
        item = self.find_url(url)
        if item is None:
            item = self.add(url, title, top=True)
        else:
            if title and not item.title:
                item.title = title
            self.model.move(item.id, 0)
            if item.id != self._current:
                _reset_progress(item, WAITING)
                self._status(item)
        if self._current is not None and self._current != item.id and self._current not in self._cancel_reason:
            self._interrupt(self._current, WAITING)
        self._schedule_save()
        if not self._running:
            self._run_done = 0
            self._run_failed = 0
        self._set_running(True)
        self._next()
        return item

    # -- queue control -----------------------------------------------------------------
    def start(self) -> bool:
        """Run the queue; paused items are resumed. False when nothing is left to download."""
        for item in self.model.items():
            if item.status == PAUSED:
                _reset_progress(item, WAITING)
                self._status(item)
        if self._cancel_reason.get(self._current) in (PAUSED, WAITING):
            self._cancel_reason[self._current] = WAITING  # paused a moment ago: it runs again first
        if self._current is None and not any(i.status == WAITING for i in self.model.items()):
            return False
        if not self._running:
            self._run_done = 0
            self._run_failed = 0
        self._set_running(True)
        self._next()
        return True

    def pause(self) -> None:
        """Stop the queue; the running item becomes paused (resumed by start())."""
        self._set_running(False)
        if self._current is not None:
            self._interrupt(self._current, PAUSED)

    def stop(self) -> None:
        """Stop the queue; the running item goes back to waiting."""
        self._set_running(False)
        if self._current is not None:
            self._interrupt(self._current, WAITING)

    def pause_item(self, item_id: str) -> None:
        """Pause one item; the queue goes on with the next one."""
        item = self.find(item_id)
        if item is None:
            return
        if item_id == self._current:
            self._interrupt(item_id, PAUSED)
        elif item.status == WAITING:
            item.status = PAUSED
            self._status(item)

    def cancel_item(self, item_id: str) -> None:
        """Skip one item (until retry); the queue goes on with the next one."""
        item = self.find(item_id)
        if item is None:
            return
        if item_id == self._current:
            self._interrupt(item_id, CANCELLED)
        elif item.status in (WAITING, PAUSED):
            _reset_progress(item, CANCELLED)
            self._status(item)

    def retry(self, item_id: str) -> None:
        """Download a failed, cancelled, paused or done item again (the queue starts if it stands)."""
        item = self.find(item_id)
        if item is None or item_id == self._current or item.status not in RESETTABLE:
            return
        _reset_progress(item, WAITING)
        self._status(item)
        if self._running:
            self._next()
        else:
            self.start()

    resume = retry

    def remove(self, item_id: str) -> None:
        """Take an item out of the queue (a running one is cancelled first). Files stay."""
        if item_id == self._current:
            self._interrupt(item_id, REMOVED)
        if self.model.remove(item_id) is not None:
            self._schedule_save()

    def clear_finished(self) -> int:
        """Remove the done items; returns how many."""
        done = [i.id for i in self.model.items() if i.status == DONE]
        for item_id in done:
            self.model.remove(item_id)
        if done:
            self._schedule_save()
        return len(done)

    def move(self, item_id: str, to_row: int) -> None:
        if self.model.move(item_id, to_row):
            self._schedule_save()

    def move_up(self, item_id: str) -> None:
        row = self.model.row_of(item_id)
        if row > 0:
            self.move(item_id, row - 1)

    def move_down(self, item_id: str) -> None:
        row = self.model.row_of(item_id)
        if row >= 0:
            self.move(item_id, row + 1)

    def move_items(self, item_ids, before_row: int) -> None:
        """Move items (kept in their queue order) so they stand before the item that is at
        before_row now (len(queue) = at the end); what a drag and drop of rows does."""
        items = self.model.items()
        moving = [i.id for i in items if i.id in set(item_ids)]
        if not moving:
            return
        before_row = max(0, min(before_row, len(items)))
        rest = [i.id for i in items if i.id not in moving]
        insert_at = before_row - sum(1 for i in items[:before_row] if i.id in moving)
        order = rest[:insert_at] + moving + rest[insert_at:]
        changed = False
        for row, item_id in enumerate(order):
            changed |= self.model.move(item_id, row)
        if changed:
            self._schedule_save()

    # -- persistence -------------------------------------------------------------------
    def load(self) -> int:
        """Read the saved queue (replacing the current one); returns the number of items."""
        if not self.store_path:
            return 0
        items = load_items(self.store_path)
        self.model.set_items(items)
        log.info("queue restored: %d items from %s", len(items), self.store_path)
        return len(items)

    def save(self) -> None:
        self._save_timer.stop()
        if not self.store_path:
            return
        try:
            save_items(self.store_path, self.model.items())
        except OSError:
            log.exception("queue could not be saved to %s", self.store_path)

    def shutdown(self, wait_ms: int = 3000) -> None:
        """Before the app closes: stop the running download (it comes back as waiting) and save."""
        self._running = False
        if self._current is not None:
            self._interrupt(self._current, WAITING)
            item = self.find(self._current)
            if item is not None:
                _reset_progress(item, WAITING)
        self.save()
        if wait_ms:
            self._pool.waitForDone(wait_ms)

    # -- internals ---------------------------------------------------------------------
    def _schedule_save(self) -> None:
        if self.store_path:
            self._save_timer.start()

    def _set_running(self, running: bool) -> None:
        if running != self._running:
            self._running = running
            self.running_changed.emit(running)

    def _status(self, item: DownloadItem) -> None:
        self.model.changed(item.id)
        self.status_changed.emit(item.id, item.status)
        self._schedule_save()

    def _interrupt(self, item_id: str, reason: str) -> None:
        self._cancel_reason[item_id] = reason
        if self._cancel_event is not None:
            self._cancel_event.set()

    def _next(self) -> None:
        if not self._running or self._current is not None:
            return
        item = next((i for i in self.model.items() if i.status == WAITING), None)
        if item is None:
            self._set_running(False)
            log.info("queue finished: %d done, %d failed", self._run_done, self._run_failed)
            self.queue_finished.emit(self._run_done, self._run_failed)
            return
        if self._prepare is not None:
            self._prepare()
        self._current = item.id
        self._cancel_event = threading.Event()
        item.status = DOWNLOADING
        item.error = ""
        self._status(item)
        # The signals object lives on the GUI thread (parent: the manager), so the runner's
        # emits from the pool thread arrive here queued and in order; deleted after 'finished'.
        signals = _RunnerSignals(self)
        signals.progress.connect(self._on_progress)
        signals.finished.connect(self._on_finished)
        self._pool.start(_ItemRunner(self._download, item, self._cancel_event, signals))

    def _on_progress(self, item_id: str, state: dict) -> None:
        if item_id != self._current or item_id in self._cancel_reason:
            return  # a late update of an item that was stopped or removed
        item = self.model.find(item_id)
        if item is None:
            return
        old_status = item.status
        state = {k: v for k, v in state.items() if k != "status" or v in ACTIVE}
        self.model.update(item_id, state)
        if item.status != old_status:
            self.status_changed.emit(item_id, item.status)
        self.item_progress.emit(item_id, dict(state, status=item.status))

    def _on_finished(self, item_id: str, outcome: str, payload) -> None:
        sender = self.sender()
        if sender is not None:
            sender.deleteLater()
        if item_id != self._current:
            return
        self._current = None
        self._cancel_event = None
        reason = self._cancel_reason.pop(item_id, None)
        item = self.model.find(item_id)
        if item is not None and reason != REMOVED:
            if outcome == DONE and reason is None:
                item.apply(payload or {})
                item.status = DONE
                item.stage = ""
                item.percent = 100.0
                self._run_done += 1
            elif outcome == FAILED and reason is None:
                _reset_progress(item, FAILED)
                item.error = payload or "failed"
                self._run_failed += 1
            elif outcome == DONE:
                # it finished before the interrupt took effect
                item.apply(payload or {})
                item.status = DONE
                item.stage = ""
                self._run_done += 1
            else:
                _reset_progress(item, reason or CANCELLED)
            self._status(item)
            self.item_progress.emit(item_id, {k: getattr(item, k) for k in
                                              ("status", "stage", "percent", "downloaded_bytes", "total_bytes",
                                               "speed", "eta", "filepath", "error")})
        self._next()
