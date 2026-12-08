"""QueueView: the QListView of the download queue (docs/ui-redesign.md, 'Target layout').

A click selects (never removes); Ctrl/Shift+click select several rows; Delete removes the
selected rows; Ctrl+V pastes URLs; rows are reordered by drag and drop, and links dropped
from outside are added. The view only reports these as signals; DownloadsPanel acts on them.
"""
from __future__ import annotations

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QAbstractItemView, QListView

from downloads.queue import ID_MIME, ITEM_ROLE
from widgets.downloads.delegate import QueueDelegate
from widgets.downloads.thumbs import ThumbnailCache
from widgets.downloads.rows import bar_percent, is_running


class QueueView(QListView):
    remove_requested = Signal(list)  # item ids
    paste_requested = Signal()
    move_requested = Signal(list, int)  # (item ids, row they go before)
    text_dropped = Signal(str)  # text or links dropped from outside

    ANIMATION_MS = 40

    def __init__(self, parent=None, thumb_dir=None):
        super().__init__(parent)
        self.setObjectName("queue_view")
        self.hover_pos = None  # mouse position in the viewport, read by the delegate
        self.thumbs = ThumbnailCache(thumb_dir, parent=self) if thumb_dir else None
        if self.thumbs is not None:
            self.thumbs.loaded.connect(lambda _id: self.viewport().update())
        self.delegate = QueueDelegate(self, thumbs=self.thumbs)
        self.setItemDelegate(self.delegate)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setUniformItemSizes(False)
        self.setMouseTracking(True)
        self.viewport().setAttribute(Qt.WA_Hover)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setDragDropOverwriteMode(False)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self._animation = QTimer(self)
        self._animation.setInterval(self.ANIMATION_MS)
        self._animation.timeout.connect(self._animate)

    # -- selection ---------------------------------------------------------------------
    def selected_ids(self) -> list[str]:
        """Ids of the selected rows, in queue order."""
        rows = sorted(index.row() for index in self.selectionModel().selectedRows())
        model = self.model()
        return [model.index(row, 0).data(ITEM_ROLE).id for row in rows]

    def select_id(self, item_id: str) -> None:
        model = self.model()
        for row in range(model.rowCount()):
            index = model.index(row, 0)
            if index.data(ITEM_ROLE).id == item_id:
                self.setCurrentIndex(index)
                self.scrollTo(index)
                return

    # -- indeterminate bars ------------------------------------------------------------
    def _animated_rows(self) -> list[int]:
        model = self.model()
        rows = []
        for row in range(model.rowCount() if model else 0):
            item = model.index(row, 0).data(ITEM_ROLE)
            if item is not None and is_running(item) and bar_percent(item) is None:
                rows.append(row)
        return rows

    def refresh_animation(self) -> None:
        """Run the moving segment only while a running row has no percent (starting, merging)."""
        if self._animated_rows():
            if not self._animation.isActive():
                self._animation.start()
        else:
            self._animation.stop()

    def _animate(self) -> None:
        self.delegate.phase = (self.delegate.phase + 0.025) % 1.0
        rows = self._animated_rows()
        if not rows:
            self._animation.stop()
        for row in rows:
            self.viewport().update(self.visualRect(self.model().index(row, 0)))

    # -- mouse and keys ----------------------------------------------------------------
    def _update_at(self, pos) -> None:
        if pos is not None:
            index = self.indexAt(pos)
            if index.isValid():
                self.viewport().update(self.visualRect(index))

    def mouseMoveEvent(self, event):
        old = self.hover_pos
        self.hover_pos = event.position().toPoint()
        self._update_at(old)
        self._update_at(self.hover_pos)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        old = self.hover_pos
        self.hover_pos = None
        self._update_at(old)
        super().leaveEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Delete and event.modifiers() in (Qt.NoModifier, Qt.KeypadModifier):
            ids = self.selected_ids()
            if ids:
                self.remove_requested.emit(ids)
            event.accept()
            return
        if event.matches(QKeySequence.Paste):
            self.paste_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    # -- drag and drop -----------------------------------------------------------------
    def _internal(self, event) -> bool:
        return event.source() is self and event.mimeData().hasFormat(ID_MIME)

    @staticmethod
    def _external_text(event) -> str:
        data = event.mimeData()
        if data.hasUrls():
            return "\n".join(url.toString() for url in data.urls())
        return data.text() if data.hasText() else ""

    def dragEnterEvent(self, event):
        if not self._internal(event) and self._external_text(event):
            event.setDropAction(Qt.CopyAction)
            event.accept()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if not self._internal(event) and self._external_text(event):
            event.setDropAction(Qt.CopyAction)
            event.accept()
            return
        super().dragMoveEvent(event)

    def drop_row(self, pos) -> int:
        """Row an item dropped at pos goes before: the hovered row, or the next one when the
        mouse is on its lower half; the end below the last row."""
        index = self.indexAt(pos)
        if not index.isValid():
            return self.model().rowCount()
        rect = self.visualRect(index)
        return index.row() + (1 if pos.y() > rect.center().y() else 0)

    def dropEvent(self, event):
        if self._internal(event):
            ids = bytes(event.mimeData().data(ID_MIME)).decode().split("\n")
            self.move_requested.emit([i for i in ids if i], self.drop_row(event.position().toPoint()))
        else:
            text = self._external_text(event)
            if text:
                self.text_dropped.emit(text)
        # The move is done by the manager: tell the drag nothing is left to remove at the source
        event.setDropAction(Qt.IgnoreAction)
        event.accept()
        self.stopAutoScroll()
        self.setState(QAbstractItemView.NoState)
        self.viewport().update()
