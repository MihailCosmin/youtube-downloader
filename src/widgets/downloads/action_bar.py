"""Action bar of the downloads panel: what the browser shows, and only the actions that fit
it (docs/ui-redesign.md, 'Target layout')."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QPushButton, QSizePolicy

from widgets.downloads.page import BLANK, OTHER, PLAYLIST, VIDEO, VIDEO_IN_PLAYLIST, PageInfo

CAPTIONS = {
    VIDEO: "Video on this page",
    VIDEO_IN_PLAYLIST: "Video of a playlist on this page",
    PLAYLIST: "Playlist on this page",
    OTHER: "Nothing to download on this page",
    BLANK: "Nothing to download on this page",
}
HINT = "Open a video or a playlist"


class ElidedLabel(QLabel):
    """QLabel that shows its text on one line, elided at the right to fit its width; the
    full text is in the tooltip."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self._full = ""
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setMinimumWidth(40)
        self.set_full_text(text)

    def full_text(self) -> str:
        return self._full

    def set_full_text(self, text: str) -> None:
        self._full = text or ""
        self.setToolTip(self._full)
        self._elide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        width = max(0, self.width() - 2)
        super().setText(QFontMetrics(self.font()).elidedText(self._full, Qt.ElideRight, width))


class ActionBar(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("action_bar")
        self.caption = QLabel(CAPTIONS[BLANK])
        self.caption.setObjectName("page_caption")
        self.page_title = ElidedLabel(HINT)
        self.page_title.setObjectName("page_title")
        self.download_now_button = QPushButton("Download now")
        self.download_now_button.setObjectName("download_now_button")
        self.add_button = QPushButton("Add to queue")
        self.add_button.setObjectName("add_to_queue_button")
        self.playlist_button = QPushButton("Add playlist")
        self.playlist_button.setObjectName("add_playlist_button")
        for button in (self.download_now_button, self.add_button, self.playlist_button):
            button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            button.setMinimumHeight(30)
            button.setCursor(Qt.PointingHandCursor)

        layout = QGridLayout(self)
        layout.setContentsMargins(6, 4, 6, 6)
        layout.setHorizontalSpacing(6)
        layout.setVerticalSpacing(4)
        layout.addWidget(self.caption, 0, 0, 1, 2)
        layout.addWidget(self.page_title, 1, 0, 1, 2)
        layout.addWidget(self.download_now_button, 2, 0)
        layout.addWidget(self.add_button, 2, 1)
        layout.addWidget(self.playlist_button, 3, 0, 1, 2)
        self.page = PageInfo(BLANK)
        self.set_page(self.page)

    def set_page(self, page: PageInfo, queued: bool = False, playlist_count: int | None = None,
                 reading_playlist: bool = False) -> None:
        """Show a page. queued: its video is in the queue already; playlist_count: number of
        videos of its playlist once read; reading_playlist: the playlist is being read for an add."""
        self.page = page
        self.caption.setText(CAPTIONS.get(page.kind, CAPTIONS[OTHER]))
        self.page_title.set_full_text(page.title or HINT)
        self.download_now_button.setEnabled(page.has_video)
        self.download_now_button.setToolTip("Download this video now (it goes to the top of the queue)"
                                            if page.has_video else "Open a video to download it")
        self.add_button.setEnabled(page.has_video and not queued)
        self.add_button.setText("In the queue" if page.has_video and queued else "Add to queue")
        self.add_button.setToolTip("This video is in the queue already" if queued else
                                   "Add this video at the end of the queue")
        if reading_playlist:
            text = "Reading playlist…"
        elif playlist_count is not None:
            text = f"Add playlist ({playlist_count})"
        else:
            text = "Add playlist"
        self.playlist_button.setText(text)
        self.playlist_button.setEnabled(page.has_playlist and not reading_playlist)
        self.playlist_button.setToolTip("Add the videos of this playlist to the queue" if page.has_playlist
                                        else "Open a playlist to add its videos")
