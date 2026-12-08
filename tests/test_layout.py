"""PanelSplitter (widgets/splitter.py) and the settings page layout, offscreen: panel width
default / saved / clamped, the browser absorbs window resizes, drag is reported once (debounced),
hide and show keep the width, settings page works at small and large sizes."""
import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from widgets.settings import SettingsPage, SettingsWidget
from widgets.splitter import DEFAULT_PANEL_WIDTH, MIN_BROWSER_WIDTH, MIN_PANEL_WIDTH, PanelSplitter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(autouse=True)
def _qapp():
    return QApplication.instance() or QApplication([])


def make(panel_width=DEFAULT_PANEL_WIDTH, size=(1200, 600)):
    panel, browser = QWidget(), QWidget()
    splitter = PanelSplitter(panel, browser, panel_width=panel_width)
    splitter.resize(*size)
    splitter.show()
    QApplication.processEvents()
    return splitter, panel, browser


def test_default_width_is_400_and_browser_takes_the_rest():
    splitter, panel, browser = make()
    assert panel.width() == 400
    assert panel.width() + splitter.handleWidth() + browser.width() == splitter.width()


def test_saved_width_is_used_and_clamped_to_the_minimum():
    splitter, panel, _ = make(panel_width=520)
    assert panel.width() == 520
    splitter2, panel2, _ = make(panel_width=50)
    assert panel2.width() == MIN_PANEL_WIDTH


def test_saved_width_is_clamped_to_leave_room_for_the_browser():
    splitter, panel, browser = make(panel_width=5000, size=(900, 500))
    assert browser.width() >= MIN_BROWSER_WIDTH
    assert panel.width() == 900 - splitter.handleWidth() - MIN_BROWSER_WIDTH


def test_panel_keeps_its_width_when_the_window_resizes():
    splitter, panel, browser = make()
    splitter.resize(1800, 700)
    QApplication.processEvents()
    assert panel.width() == 400
    assert browser.width() == 1800 - 400 - splitter.handleWidth()
    splitter.resize(900, 700)
    QApplication.processEvents()
    assert panel.width() == 400


def test_width_applied_when_the_splitter_is_shown_late():
    panel, browser = QWidget(), QWidget()
    splitter = PanelSplitter(panel, browser, panel_width=450)
    splitter.resize(1000, 400)  # not shown yet: no layout pass
    splitter.show()
    QApplication.processEvents()
    assert panel.width() == 450


def test_drag_reports_the_new_width_once():
    splitter, panel, _ = make()
    seen = []
    splitter.panel_width_changed.connect(seen.append)
    for x in (430, 480, 520):
        splitter.setSizes([x, splitter.width() - x - splitter.handleWidth()])
        splitter.splitterMoved.emit(x, 1)
    assert seen == []  # debounced
    QTest.qWait(600)
    assert seen == [520]
    assert splitter.panel_width() == 520


def test_flush_reports_a_pending_width_at_once():
    splitter, _, _ = make()
    seen = []
    splitter.panel_width_changed.connect(seen.append)
    splitter.setSizes([480, splitter.width() - 480 - splitter.handleWidth()])
    splitter.splitterMoved.emit(480, 1)
    splitter.flush()
    assert seen == [480]
    splitter.flush()
    assert seen == [480]


def test_hide_and_show_panel_keeps_the_width():
    splitter, panel, browser = make(panel_width=470)
    splitter.set_panel_visible(False)
    QApplication.processEvents()
    assert not splitter.panel_visible()
    assert browser.width() == splitter.width()
    splitter.set_panel_visible(True)
    QApplication.processEvents()
    assert splitter.panel_visible()
    assert panel.width() == 470


def test_hiding_the_panel_does_not_overwrite_the_saved_width():
    splitter, _, _ = make(panel_width=470)
    seen = []
    splitter.panel_width_changed.connect(seen.append)
    splitter.set_panel_visible(False)
    splitter.splitterMoved.emit(0, 1)
    QTest.qWait(600)
    assert seen == [] and splitter.panel_width() == 470


def test_set_panel_width_moves_the_handle():
    splitter, panel, _ = make()
    splitter.set_panel_width(560)
    QApplication.processEvents()
    assert panel.width() == 560


# ------------------------------------------------------------------ settings page
class StubWindow(QWidget):
    """What SettingsWidget needs from the main window."""

    def __init__(self):
        super().__init__()
        self.config = {"theme": ("Dark", False), "accent": ("Red", False), "download_location": ("C:/x", True)}

    def update_config(self, key, value, youtube):
        self.config[key] = (value, youtube)


@pytest.fixture
def settings(monkeypatch):
    monkeypatch.chdir(ROOT)
    stub = StubWindow()
    widget = SettingsWidget(parent=stub)
    page = SettingsPage(widget)
    yield page, widget
    page.deleteLater()
    stub.deleteLater()


@pytest.mark.parametrize("size", [(500, 400), (1000, 700), (2400, 1300)])
def test_settings_page_lays_out_at_any_window_size(settings, size):
    page, widget = settings
    page.resize(*size)
    page.show()
    QApplication.processEvents()
    assert page.width() == size[0] and page.height() == size[1]  # the page never forces the window size
    cols = [widget.settings_layout.itemAt(i).geometry() for i in range(3)]
    assert min(c.width() for c in cols) > 0
    if widget.width() > size[0]:  # too small for the content: it scrolls instead
        assert page.horizontalScrollBar().maximum() > 0
    else:
        assert abs(cols[1].width() - cols[2].width()) <= 2
        assert cols[0].width() >= cols[1].width() - 2
        if size[0] >= 1600:  # wide enough: the three columns share the width equally
            assert max(c.width() for c in cols) - min(c.width() for c in cols) <= 2
        assert page.horizontalScrollBar().maximum() == 0


def test_settings_page_fills_a_large_window(settings):
    page, widget = settings
    page.resize(2400, 1300)
    page.show()
    QApplication.processEvents()
    assert widget.width() == page.viewport().width()


def test_settings_page_has_no_fixed_sizes(settings):
    page, widget = settings
    for child in [widget] + widget.findChildren(QWidget):
        assert child.maximumWidth() >= 16777215, child.objectName() or child
        assert child.minimumWidth() < 600, child.objectName() or child
