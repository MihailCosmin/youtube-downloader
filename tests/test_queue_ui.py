"""pytest-qt tests of the queue UI (UI8): QueueModel signals, QueueManager with a fake downloader
(signals, order, stages), and the QueueDelegate: elision of the title, exact progress text that
is not clipped at the narrowest and the default panel width, nothing painted outside the row
padding or under the hover buttons, in both themes."""
import pytest
from PySide6.QtCore import QModelIndex, QThreadPool, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionViewItem

from downloads.progress import (CANCELLED, DONE, DOWNLOADING, FAILED, PAUSED, PROCESSING, WAITING,
                                DownloadItem, progress_text)
from downloads.queue import ITEM_ROLE, QueueManager, QueueModel
from test_queue import FakeDownloader
from widgets.downloads import DownloadsPanel
from widgets.downloads.delegate import (BUTTON, ICON, PAD_X, PAD_Y, THUMB_W, QueueDelegate, RowColors,
                                        small_font)
from widgets.downloads.rows import hover_actions, row_text
from themes.theme import render_qss
from widgets.splitter import MIN_PANEL_WIDTH

LONG_TITLE = ("Ivan Turbinca | Povești pentru copii | Children's Story in Romanian with a very long "
              "title that never fits into a narrow panel")
M = 1024 * 1024


def yt(n: int) -> str:
    return f"https://www.youtube.com/watch?v=video{n:06d}"


@pytest.fixture(scope="module", autouse=True)
def system_font(qapp):
    """The font of a Windows desktop (Segoe UI 9 pt) so text widths are the real ones."""
    old = QApplication.font()
    if "Segoe UI" in QFontDatabase.families():
        QApplication.setFont(QFont("Segoe UI", 9))
    yield
    QApplication.setFont(old)


# -- model -----------------------------------------------------------------------------------
def test_model_signals_for_every_change(qtbot):
    model = QueueModel()
    with qtbot.waitSignal(model.rowsInserted) as inserted:
        model.append(DownloadItem(id="a", url="https://x/a", title="A"))
    assert inserted.args[1:] == [0, 0]
    with qtbot.waitSignal(model.rowsInserted):
        model.insert(0, DownloadItem(id="b", url="https://x/b", title="B"))
    assert [i.id for i in model.items()] == ["b", "a"]

    with qtbot.waitSignal(model.dataChanged) as changed:
        model.update("a", {"status": DOWNLOADING, "percent": 12.5})
    top, bottom = changed.args[:2]
    assert top.row() == bottom.row() == 1
    with qtbot.assertNotEmitted(model.dataChanged):
        model.update("zz", {"status": DONE})  # unknown id: nothing changes

    with qtbot.waitSignal(model.rowsMoved):
        assert model.move("a", 0)
    with qtbot.waitSignal(model.rowsRemoved) as removed:
        model.remove("b")
    assert removed.args[1:] == [1, 1]
    with qtbot.waitSignal(model.modelReset):
        model.set_items([DownloadItem(id="c", url="https://x/c")])
    assert [i.id for i in model.items()] == ["c"]


def test_model_text_roles_follow_the_item(qtbot):
    model = QueueModel()
    model.append(DownloadItem(id="a", url="https://x/a", title=""))
    index = model.index(0)
    assert index.data(Qt.DisplayRole) == "https://x/a"  # no title yet: the URL
    model.update("a", {"title": "Now with a title"})
    assert index.data(Qt.DisplayRole) == "Now with a title"
    assert index.data(Qt.ToolTipRole) == "Now with a title\nhttps://x/a"
    assert model.index(5, 0).data(Qt.DisplayRole) is None
    assert model.rowCount(QModelIndex()) == 1
    assert model.rowCount(index) == 0  # a list: no children


# -- manager with the fake downloader --------------------------------------------------------
@pytest.fixture
def fake():
    return FakeDownloader()


@pytest.fixture
def manager(qtbot, fake):
    pool = QThreadPool()
    m = QueueManager(fake, store_path=None, pool=pool)
    yield m
    for item in m.items():
        fake.release(item.url)
    m.stop()
    pool.waitForDone(5000)


def test_item_goes_through_every_status_in_order(qtbot, manager):
    item = manager.add(yt(1), "One")
    seen = []
    manager.status_changed.connect(lambda item_id, status: seen.append(status))
    with qtbot.waitSignal(manager.queue_finished, timeout=10000) as finished:
        manager.start()
    assert finished.args == [1, 0]
    assert seen[0] == DOWNLOADING and seen[-1] == DONE
    assert PROCESSING in seen and seen.index(PROCESSING) < seen.index(DONE)
    assert manager.find(item.id).filepath == "/out/1.mp4"


def test_failed_item_has_a_clean_short_error_and_the_queue_goes_on(qtbot, manager):
    manager.add(yt(1) + "fail", "Broken")  # url ends in "fail": the fake raises a DownloadError with ANSI colours
    manager.add(yt(2), "Fine")
    with qtbot.waitSignal(manager.queue_finished, timeout=10000) as finished:
        manager.start()
    assert finished.args == [1, 1]
    broken, fine = manager.items()
    assert (broken.status, fine.status) == (FAILED, DONE)
    assert broken.error == "HTTP Error 403: Forbidden"  # no "ERROR:" prefix, no escape codes
    assert row_text(broken).status == "Failed: HTTP Error 403: Forbidden"


def test_progress_of_the_running_item_reaches_the_row_text(qtbot, manager, fake):
    url = yt(1)
    fake.hold.add(url)
    item = manager.add(url, "Held")
    manager.start()
    qtbot.waitUntil(lambda: manager.find(item.id).percent == 42.5, timeout=10000)
    text = row_text(manager.find(item.id))
    assert text.status == "42.5 % · video 1/2"
    assert text.detail == "425 / 1000 B"
    fake.release(url)
    qtbot.waitUntil(lambda: manager.find(item.id).status == DONE, timeout=10000)


def test_cancelled_item_waits_for_retry(qtbot, manager, fake):
    url = yt(1)
    fake.hold.add(url)
    item = manager.add(url, "Held")
    manager.start()
    qtbot.waitUntil(lambda: manager.find(item.id).status == DOWNLOADING, timeout=10000)
    with qtbot.waitSignal(manager.status_changed, check_params_cb=lambda i, s: s == CANCELLED, timeout=10000):
        manager.cancel_item(item.id)
    assert manager.find(item.id).status == CANCELLED
    manager.retry(item.id)
    fake.release(url)
    qtbot.waitUntil(lambda: manager.find(item.id).status == DONE, timeout=10000)


# -- delegate: text and painting -------------------------------------------------------------
@pytest.fixture
def view_env(qtbot, fake):
    pool = QThreadPool()
    manager = QueueManager(fake, store_path=None, pool=pool)
    panel = DownloadsPanel(manager, pool=pool, thumb_dir=None)
    qtbot.addWidget(panel)
    apply_theme(panel, True)
    panel.resize(MIN_PANEL_WIDTH, 600)
    panel.show()
    qtbot.waitExposed(panel)
    env = type("Env", (), dict(panel=panel, manager=manager, view=panel.view))
    yield env
    manager.stop()
    pool.waitForDone(5000)


def apply_theme(panel, dark, accent="Red"):
    """What the main window does on a theme change: the stylesheet and the delegate colours."""
    panel.setStyleSheet(render_qss("dark" if dark else "light", accent))
    panel.set_theme(dark, accent)
    QApplication.processEvents()


def option(view, row, selected=False):
    opt = QStyleOptionViewItem()
    opt.rect = view.visualRect(view.model().index(row, 0))
    opt.font = view.font()
    opt.fontMetrics = view.fontMetrics()
    opt.state = QStyle.State_Enabled | (QStyle.State_Selected if selected else QStyle.State_None)
    return opt


def add(env, status, title=LONG_TITLE, **fields):
    item = env.manager.add(yt(len(env.manager.items()) + 1), title)
    item.apply(dict(status=status, **fields))
    env.manager.model.changed(item.id)
    return item


RUNNING = dict(stage="video 1/2", percent=62.4, downloaded_bytes=int(30.1 * M), total_bytes=int(48.2 * M),
               speed=int(3.4 * M), eta=5)


def text_geometry(view, row, with_thumbs=False):
    """(left of the text, right edge available to the second line) of a row, like the delegate."""
    opt = option(view, row)
    left = opt.rect.left() + PAD_X + (THUMB_W + 8 if with_thumbs else 0) + ICON + 8
    return left, opt.rect.right() - PAD_X


def test_size_hint_gives_the_running_row_a_third_line(view_env):
    env = view_env
    waiting = add(env, WAITING)
    running = add(env, DOWNLOADING, **RUNNING)
    delegate = env.view.delegate
    waiting_h = delegate.sizeHint(option(env.view, 0), env.manager.model.index(0)).height()
    running_h = delegate.sizeHint(option(env.view, 1), env.manager.model.index(1)).height()
    assert running_h > waiting_h
    assert waiting_h >= 2 * PAD_Y + BUTTON  # room for the hover buttons
    assert waiting.status == WAITING and running.status == DOWNLOADING


class NoThumbs:
    """Stands in for ThumbnailCache: the placeholder is drawn, no network."""

    def pixmap(self, item):
        return None


@pytest.mark.parametrize("thumbs", [False, True], ids=["no-thumbs", "thumbs"])
@pytest.mark.parametrize("width", [MIN_PANEL_WIDTH, 400, 700])
def test_exact_progress_text_fits_without_elision(view_env, width, thumbs):
    """At the narrowest and the default panel width the status beside the bar and the
    '30.1 / 48.2 MB · 3.4 MB/s · 0:05 left' line are shown whole, not elided (also with the
    64 px thumbnail the app draws left of every row)."""
    env = view_env
    if thumbs:
        env.view.delegate.thumbs = NoThumbs()
    env.panel.resize(width, 600)
    QApplication.processEvents()
    add(env, DOWNLOADING, **RUNNING)
    texts = row_text(env.manager.items()[0])
    assert texts.status == "62.4 % · video 1/2"
    assert texts.detail == "30.1 / 48.2 MB · 3.4 MB/s · 0:05 left" == progress_text(env.manager.items()[0].to_dict())

    opt = option(env.view, 0)
    sfm = QFontMetrics(small_font(opt.font))
    left, right = text_geometry(env.view, 0, thumbs)
    available = right - left
    status_w = min(sfm.horizontalAdvance(texts.status) + 2, int(available * 0.55))  # the delegate's rule
    assert sfm.elidedText(texts.status, Qt.ElideRight, status_w) == texts.status
    assert sfm.elidedText(texts.detail, Qt.ElideRight, available) == texts.detail
    # the bar keeps a usable length next to the status text
    assert available - status_w - 8 >= 60


@pytest.mark.parametrize("status,fields,expected", [
    (DONE, dict(total_bytes=int(48.2 * M), filepath="x.mp4"), "Done · 48.2 MB"),
    (WAITING, {}, "Waiting"),
    (PAUSED, dict(percent=41.0), "Paused · 41.0 %"),
    (CANCELLED, {}, "Cancelled"),
    (FAILED, dict(error="HTTP Error 403: Forbidden"), "Failed: HTTP Error 403: Forbidden"),
])
def test_second_line_of_resting_rows_fits_at_minimum_width(view_env, status, fields, expected):
    env = view_env
    add(env, status, **fields)
    texts = row_text(env.manager.items()[0])
    assert texts.status == expected
    opt = option(env.view, 0)
    sfm = QFontMetrics(small_font(opt.font))
    left, right = text_geometry(env.view, 0)
    assert sfm.horizontalAdvance(expected) <= right - left


def test_long_title_is_elided_at_the_right_before_the_buttons(view_env):
    env = view_env
    add(env, WAITING)
    opt = option(env.view, 0)
    item = env.manager.items()[0]
    left, _right = text_geometry(env.view, 0)
    buttons = env.view.delegate.button_rects(opt, item)
    assert [name for name, _ in buttons] == hover_actions(item)
    title_right = buttons[0][1].left() - 6
    fm = QFontMetrics(opt.font)
    assert fm.horizontalAdvance(LONG_TITLE) > title_right - left  # it really does not fit
    elided = fm.elidedText(LONG_TITLE, Qt.ElideRight, title_right - left)
    assert elided.endswith("…") and LONG_TITLE.startswith(elided[:-1])
    assert fm.horizontalAdvance(elided) <= title_right - left
    # ... and the full title is in the tooltip
    assert row_text(item).tooltip == f"{LONG_TITLE}\n{item.url}"
    # buttons stay inside the row, do not overlap, and are all fully visible
    rects = [r for _, r in buttons]
    assert all(opt.rect.contains(r) for r in rects)
    assert all(a.right() < b.left() for a, b in zip(rects, rects[1:]))


def test_short_title_is_not_elided(view_env):
    env = view_env
    env.panel.resize(700, 600)
    QApplication.processEvents()
    add(env, WAITING, title="Harap Alb")
    opt = option(env.view, 0)
    item = env.manager.items()[0]
    buttons = env.view.delegate.button_rects(opt, item)
    left, _ = text_geometry(env.view, 0)
    fm = QFontMetrics(opt.font)
    assert fm.elidedText("Harap Alb", Qt.ElideRight, buttons[0][1].left() - 6 - left) == "Harap Alb"


@pytest.mark.parametrize("dark", [True, False])
@pytest.mark.parametrize("width", [MIN_PANEL_WIDTH, 400, 650])
def test_nothing_is_painted_outside_the_row_padding(view_env, dark, width):
    """Every state, with a long title: no pixel in the left/right padding of any row differs from
    the background (text, icons and bars stay inside), in both themes."""
    env = view_env
    apply_theme(env.panel, dark, "Blue")
    env.panel.resize(width, 900)
    QApplication.processEvents()
    long_error = "HTTP Error 403: Forbidden " * 8
    add(env, WAITING)
    add(env, DOWNLOADING, **RUNNING)
    add(env, DOWNLOADING, stage="starting", percent=None)
    add(env, PROCESSING, stage="merging", percent=100.0, total_bytes=int(48.2 * M))
    add(env, PAUSED, percent=30.0)
    add(env, DONE, total_bytes=int(48.2 * M), filepath="x.mp4")
    add(env, FAILED, error=long_error)
    add(env, CANCELLED)
    view = env.view
    image = view.viewport().grab().toImage()
    background = image.pixelColor(image.width() - 1, image.height() - 1)  # empty area below the rows
    assert view.visualRect(view.model().index(7, 0)).bottom() < image.height() - 1
    for row in range(8):
        rect = view.visualRect(view.model().index(row, 0))
        for y in range(rect.top(), rect.bottom()):  # the separator line is at rect.bottom()
            for x in list(range(rect.left(), rect.left() + PAD_X)) + list(range(rect.right() - PAD_X + 1, rect.right() + 1)):
                assert image.pixelColor(x, y) == background, f"row {row} paints outside its padding at {x},{y}"


def has_ink(image, rect, fill) -> bool:
    return any(image.pixelColor(x, y) != fill
               for y in range(rect.top(), rect.bottom() + 1) for x in range(rect.left(), rect.right() + 1))


def test_hover_buttons_appear_on_hover_and_the_title_leaves_a_gap_before_them(view_env):
    env = view_env
    add(env, WAITING, title="Harap Alb")  # short: nothing under the buttons when they are hidden
    add(env, WAITING)  # long: runs to the buttons when they are shown
    view = env.view
    row0 = view.visualRect(view.model().index(0, 0))
    buttons = view.delegate.button_rects(option(view, 0), env.manager.items()[0])
    inner = [r.adjusted(5, 5, -5, -5) for _, r in buttons]
    rest = view.viewport().grab().toImage()
    plain = rest.pixelColor(row0.left() + 1, row0.top() + 1)  # row fill when not hovered
    assert not any(has_ink(rest, r, plain) for r in inner)  # a resting row shows no buttons
    view.hover_pos = row0.center()
    view.viewport().update()
    hovered = view.viewport().grab().toImage()
    fill = hovered.pixelColor(row0.left() + 1, row0.top() + 1)  # hover fill of the row
    assert fill != plain
    assert all(has_ink(hovered, r, fill) for r in inner)  # every button has its icon

    row1 = view.visualRect(view.model().index(1, 0))
    view.hover_pos = row1.center()
    view.viewport().update()
    hovered = view.viewport().grab().toImage()
    fill = hovered.pixelColor(row1.left() + 1, row1.top() + 1)
    left = view.delegate.button_rects(option(view, 1), env.manager.items()[1])[0][1].left()
    for y in range(row1.top() + PAD_Y, row1.top() + PAD_Y + 10):  # the 5 px left of the first button
        for x in range(left - 5, left):
            assert hovered.pixelColor(x, y) == fill, "title runs into the buttons"


def test_delegate_colours_follow_theme_and_accent(view_env):
    env = view_env
    for dark in (True, False):
        for accent in ("Red", "Blue", "Green"):
            apply_theme(env.panel, dark, accent)
            assert env.view.delegate.colors == RowColors.for_theme(dark, accent.lower())
    dark_colors = RowColors.for_theme(True, "red")
    light_colors = RowColors.for_theme(False, "red")
    assert dark_colors.text != light_colors.text and dark_colors.done != light_colors.done
    assert dark_colors.accent == light_colors.accent


def test_pressed_and_released_on_different_buttons_does_not_fire(view_env, qtbot):
    env = view_env
    add(env, WAITING)
    clicks = []
    env.view.delegate.action_clicked.connect(lambda action, item_id: clicks.append(action))
    item = env.manager.items()[0]
    buttons = env.view.delegate.button_rects(option(env.view, 0), item)
    first, second = buttons[0][1].center(), buttons[1][1].center()
    viewport = env.view.viewport()
    env.view.hover_pos = first
    qtbot.mousePress(viewport, Qt.LeftButton, pos=first)
    qtbot.mouseRelease(viewport, Qt.LeftButton, pos=second)
    assert clicks == []
    qtbot.mouseClick(viewport, Qt.LeftButton, pos=second)
    assert clicks == [buttons[1][0]]


def test_queue_label_at_the_narrowest_width_is_elided_not_cut(view_env):
    """'Queue  48 items · 5 done · 1 failed · 1 running · 41 waiting' does not fit beside the filter
    box at 300 px: it is elided with an ellipsis and the whole text is in the tooltip."""
    env = view_env
    for n in range(48):
        status = DONE if n < 5 else FAILED if n == 5 else DOWNLOADING if n == 6 else WAITING
        add(env, status, title=f"Video {n}")
    label = env.panel.queue_label
    full = label.full_text()
    assert full == "Queue  48 items · 5 done · 1 failed · 1 running · 41 waiting"
    assert label.toolTip() == full
    shown = label.text()
    assert shown.endswith("…") and full.startswith(shown[:-1])
    assert QFontMetrics(label.font()).horizontalAdvance(shown) <= label.width()
    assert label.geometry().right() < env.panel.filter_box.geometry().left()  # no overlap with the combo
    env.panel.resize(900, 600)
    QApplication.processEvents()
    assert label.text() == full  # wide enough: shown whole
