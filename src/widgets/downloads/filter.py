"""Status filter of the queue view: a QSortFilterProxyModel over the QueueModel."""
from __future__ import annotations

from PySide6.QtCore import QSortFilterProxyModel

from downloads.progress import CANCELLED, DONE, DOWNLOADING, FAILED, PAUSED, PROCESSING, WAITING
from downloads.queue import ITEM_ROLE

ALL = "all"
ACTIVE = "active"
FAILED_FILTER = "failed"
DONE_FILTER = "done"

FILTERS = ((ALL, "All"), (ACTIVE, "Active"), (FAILED_FILTER, "Failed"), (DONE_FILTER, "Done"))
_STATUSES = {
    ACTIVE: (WAITING, DOWNLOADING, PROCESSING, PAUSED),
    FAILED_FILTER: (FAILED, CANCELLED),
    DONE_FILTER: (DONE,),
}


class StatusFilterModel(QSortFilterProxyModel):
    """Shows the items of one status group (all / active / failed / done). Rows keep the
    queue order; statuses are re-checked whenever an item changes."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._mode = ALL
        self.setDynamicSortFilter(True)

    @property
    def mode(self) -> str:
        return self._mode

    def set_mode(self, mode: str) -> None:
        mode = mode if mode in (ALL, *_STATUSES) else ALL
        if mode != self._mode:
            self.beginFilterChange()
            self._mode = mode
            self.endFilterChange()

    def filterAcceptsRow(self, source_row, source_parent):
        if self._mode == ALL:
            return True
        item = self.sourceModel().index(source_row, 0, source_parent).data(ITEM_ROLE)
        return item is not None and item.status in _STATUSES[self._mode]

    def source_row_before(self, proxy_row: int) -> int:
        """Source row an item dropped before proxy_row goes before (after the last visible
        row when proxy_row is past the end)."""
        source = self.sourceModel()
        if proxy_row < self.rowCount():
            return self.mapToSource(self.index(proxy_row, 0)).row()
        if self.rowCount() == 0:
            return source.rowCount()
        return self.mapToSource(self.index(self.rowCount() - 1, 0)).row() + 1
