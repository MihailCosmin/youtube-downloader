"""Video thumbnails of the queue rows (docs/ui-redesign.md, UI7).

ThumbnailCache.pixmap(item) returns the cached thumbnail at once (memory, then disk) or None
and starts one async download with QNetworkAccessManager; the file is stored under
src/config/thumbs/<video id>.jpg and `loaded(video id)` is emitted so the view repaints.
The delegate draws a placeholder while pixmap() is None. No Qt widgets here.
"""
from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

URL_TEMPLATE = "https://i.ytimg.com/vi/{id}/mqdefault.jpg"
_ID_RE = re.compile(r"(?:[?&]v=|youtu\.be/|/shorts/|/embed/|/live/)([A-Za-z0-9_-]{6,15})")


def video_id(url: str) -> str:
    """The YouTube video id of a URL, '' when there is none (playlists, other sites)."""
    match = _ID_RE.search(url or "")
    return match.group(1) if match else ""


class ThumbnailCache(QObject):
    loaded = Signal(str)  # video id

    def __init__(self, directory, url_template: str = URL_TEMPLATE, parent=None):
        super().__init__(parent)
        self.directory = Path(directory) if directory else None
        self.url_template = url_template
        self._memory: dict[str, QPixmap] = {}
        self._pending: set[str] = set()
        self._failed: set[str] = set()  # not asked again until the app restarts
        self._net: QNetworkAccessManager | None = None

    def pixmap(self, item) -> QPixmap | None:
        vid = video_id(item.url)
        if not vid:
            return None
        cached = self._memory.get(vid)
        if cached is not None:
            return cached
        path = self._path(vid)
        if path is not None and path.is_file():
            pix = QPixmap(str(path))
            if not pix.isNull():
                self._memory[vid] = pix
                return pix
            path.unlink(missing_ok=True)  # a broken file: fetch again
        self._fetch(vid)
        return None

    def _path(self, vid: str) -> Path | None:
        return self.directory / f"{vid}.jpg" if self.directory else None

    def _fetch(self, vid: str) -> None:
        if vid in self._pending or vid in self._failed:
            return
        if self._net is None:
            self._net = QNetworkAccessManager(self)
        self._pending.add(vid)
        reply = self._net.get(QNetworkRequest(QUrl(self.url_template.format(id=vid))))
        reply.finished.connect(lambda r=reply, v=vid: self._done(r, v))

    def _done(self, reply: QNetworkReply, vid: str) -> None:
        self._pending.discard(vid)
        data = bytes(reply.readAll()) if reply.error() == QNetworkReply.NoError else b""
        reply.deleteLater()
        pix = QPixmap()
        if not data or not pix.loadFromData(data):
            self._failed.add(vid)
            return
        path = self._path(vid)
        if path is not None:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            except OSError:
                pass  # shown from memory, fetched again next run
        self._memory[vid] = pix
        self.loaded.emit(vid)
