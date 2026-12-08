"""Splitter between the downloads panel and the browser (docs/ui-redesign.md, 'Layout and theme').

No width comes from the screen size: the panel starts at DEFAULT_PANEL_WIDTH, the user drags the
handle, the browser takes whatever is left (stretch 1) and the panel keeps its width when the
window is resized. The panel width is reported (debounced) so the window can save it in config.json.
"""
from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import QSplitter, QWidget

DEFAULT_PANEL_WIDTH = 400
MIN_PANEL_WIDTH = 300
MIN_BROWSER_WIDTH = 200
SAVE_DELAY_MS = 400


class PanelSplitter(QSplitter):
    panel_width_changed = Signal(int)  # after the user stopped dragging

    def __init__(self, panel: QWidget, browser: QWidget, panel_width: int = DEFAULT_PANEL_WIDTH,
                 parent: QWidget | None = None):
        super().__init__(Qt.Horizontal, parent)
        self.panel = panel
        self.browser = browser
        self._width = max(MIN_PANEL_WIDTH, int(panel_width))
        self._apply_pending = True

        self.setChildrenCollapsible(False)
        self.setHandleWidth(5)
        self.setObjectName("panel_splitter")
        panel.setMinimumWidth(MIN_PANEL_WIDTH)
        browser.setMinimumWidth(MIN_BROWSER_WIDTH)
        self.addWidget(panel)
        self.addWidget(browser)
        self.setStretchFactor(0, 0)  # the browser absorbs window resizes, the panel keeps its width
        self.setStretchFactor(1, 1)

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(SAVE_DELAY_MS)
        self._save_timer.timeout.connect(lambda: self.panel_width_changed.emit(self._width))
        self.splitterMoved.connect(self._moved)

    # ----------------------------------------------------------------- state
    def panel_width(self) -> int:
        """The width the panel has now, or the one it will get when it is shown."""
        return self._width

    def panel_visible(self) -> bool:
        return not self.panel.isHidden()

    def set_panel_width(self, width: int) -> None:
        self._width = self._clamp(int(width))
        self._apply_pending = True
        self._apply()

    def set_panel_visible(self, visible: bool) -> None:
        if visible == self.panel_visible():
            return
        self.panel.setVisible(visible)
        if visible:
            self._apply_pending = True
            self._apply()

    # ---------------------------------------------------------------- layout
    def _available(self) -> int:
        return self.width() - self.handleWidth()

    def _clamp(self, width: int) -> int:
        top = self._available() - MIN_BROWSER_WIDTH
        if top < MIN_PANEL_WIDTH:  # window too narrow to honour both minimums: keep the panel minimum
            top = MIN_PANEL_WIDTH
        return max(MIN_PANEL_WIDTH, min(width, top))

    def _apply(self) -> None:
        """Give the panel its saved width once the splitter has a real size."""
        if not self._apply_pending or not self.panel_visible() or self._available() <= 0:
            return
        width = self._clamp(self._width)
        self.setSizes([width, max(1, self._available() - width)])
        self._apply_pending = False

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._apply()

    def flush(self) -> None:
        """Report a pending width now (window closing)."""
        if self._save_timer.isActive():
            self._save_timer.stop()
            self.panel_width_changed.emit(self._width)

    def _moved(self, _pos: int, _index: int) -> None:
        if not self.panel_visible():
            return
        width = self.sizes()[0]
        if width > 0 and width != self._width:
            self._width = width
            self._save_timer.start()
