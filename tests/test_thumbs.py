"""ThumbnailCache and the thumbnail of the queue rows (widgets/downloads/thumbs.py), offscreen.
The thumbnails come from local files through file:// URLs, no network."""
from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import QStyleOptionViewItem

from downloads.progress import DownloadItem
from downloads.queue import ITEM_ROLE, QueueManager
from test_queue import FakeDownloader, wait_until
from widgets.downloads.delegate import THUMB_H, THUMB_W
from widgets.downloads.thumbs import ThumbnailCache, video_id
from widgets.downloads.view import QueueView


def make_jpg(path, color="#ff0000"):
    img = QImage(320, 180, QImage.Format_RGB32)
    img.fill(QColor(color))
    assert img.save(str(path), "JPG")


def cache_for(tmp_path, source):
    return ThumbnailCache(tmp_path / "thumbs", url_template=(source.as_uri() + "/{id}.jpg"))


def test_video_id():
    assert video_id("https://www.youtube.com/watch?v=abcdEFG1234&list=PLx") == "abcdEFG1234"
    assert video_id("https://youtu.be/abcdEFG1234?t=5") == "abcdEFG1234"
    assert video_id("https://www.youtube.com/shorts/abcdEFG1234") == "abcdEFG1234"
    assert video_id("https://www.youtube.com/playlist?list=PLx") == ""
    assert video_id("") == ""


def test_loads_async_and_caches_on_disk(qapp, tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    make_jpg(src / "abcdEFG1234.jpg")
    cache = cache_for(tmp_path, src)
    item = DownloadItem(id="1", url="https://www.youtube.com/watch?v=abcdEFG1234")
    got = []
    cache.loaded.connect(got.append)
    assert cache.pixmap(item) is None  # placeholder while loading
    wait_until(lambda: bool(got))
    assert got == ["abcdEFG1234"]
    assert not cache.pixmap(item).isNull()
    assert (tmp_path / "thumbs" / "abcdEFG1234.jpg").is_file()
    # a new cache (next start) reads the file, without the network
    (src / "abcdEFG1234.jpg").unlink()
    again = cache_for(tmp_path, src)
    assert not again.pixmap(item).isNull()


def test_failure_is_asked_once_and_playlists_have_none(qapp, tmp_path):
    cache = cache_for(tmp_path, tmp_path / "missing")
    item = DownloadItem(id="1", url="https://www.youtube.com/watch?v=abcdEFG1234")
    assert cache.pixmap(item) is None
    wait_until(lambda: "abcdEFG1234" in cache._failed)
    assert cache.pixmap(item) is None and not cache._pending
    assert cache.pixmap(DownloadItem(id="2", url="https://www.youtube.com/playlist?list=PLx")) is None


def test_row_shows_thumbnail(qapp, tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    make_jpg(src / "abcdEFG1234.jpg", "#00ff00")
    manager = QueueManager(FakeDownloader(), store_path=None)
    view = QueueView(thumb_dir=tmp_path / "thumbs")
    view.thumbs.url_template = src.as_uri() + "/{id}.jpg"
    view.setModel(manager.model)
    view.resize(400, 200)
    manager.add("https://www.youtube.com/watch?v=abcdEFG1234", "Clip")
    index = manager.model.index(0, 0)
    option = QStyleOptionViewItem()
    option.initFrom(view)
    assert view.delegate.sizeHint(option, index).height() >= THUMB_H + 12
    wait_until(lambda: view.thumbs.pixmap(index.data(ITEM_ROLE)) is not None)
    img = QPixmap(400, 80)
    img.fill(QColor("black"))
    from PySide6.QtGui import QPainter
    option.rect = QRect(0, 0, 400, 80)
    painter = QPainter(img)
    view.delegate.paint(painter, option, index)
    painter.end()
    pixel = img.toImage().pixelColor(8 + THUMB_W // 2, 40)
    assert pixel.green() > 200 and pixel.red() < 60
