from os import mkdir
from os import listdir
from os.path import sep
from os.path import isdir
from os.path import isfile
from os.path import dirname
from os.path import splitext
from os.path import realpath
from os.path import basename
from os.path import expanduser

from re import findall
from re import sub

import logging
import sys
from sys import executable

from json import dump
from json import load

from PySide6.QtWidgets import QApplication
from PySide6.QtWidgets import QMainWindow
from PySide6.QtWidgets import QPushButton
from PySide6.QtWidgets import QHBoxLayout
from PySide6.QtWidgets import QVBoxLayout
from PySide6.QtWidgets import QComboBox
from PySide6.QtWidgets import QLineEdit
from PySide6.QtWidgets import QMenu

from PySide6.QtWebEngineCore import QWebEnginePage

from PySide6.QtNetwork import QNetworkCookie

from PySide6.QtCore import QPropertyAnimation
from PySide6.QtCore import QEasingCurve
from PySide6.QtCore import QThreadPool
from PySide6.QtCore import QPoint
from PySide6.QtCore import QUrl
from PySide6.QtCore import Qt

from PySide6.QtGui import QIcon

exe = ''
if splitext(basename(__file__))[1] == '.pyw'\
        or splitext(basename(__file__))[1] == '.py':
    exe = dirname(realpath(__file__))
elif splitext(basename(__file__))[1] == '.exe':
    exe = dirname(executable)
sys.path.append(exe)

from utils.log import setup_logging
setup_logging()

from ytb.youtube import YoutubeDLP
from ytb.presets import DEFAULT_PRESET
from downloads.progress import DONE, FAILED, PAUSED, CANCELLED, PROCESSING, WAITING
from downloads.progress import format_percent
from downloads.progress import progress_text
from downloads.queue import QueueManager
from downloads.queue import clean_page_title

from utils.thread import Worker

from widgets.center import CenterWidget
from widgets.settings import SettingsWidget
from widgets.left import LeftWidget
from widgets.right import RightWidget
from widgets.title_bar import TitleBar
from widgets.left_menu import LeftMenu
from widgets.dialogs import BubbleLabel

from utils.common import clean_path

QUEUE_FILE = "src/config/queue.json"
ACCENT = r'	color: [a-z]+;'
SVG_FILL = r' fill="[a-z]+" '

class YoutubeDownloader(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowIcon(QIcon('src/images/icons/youtube_downloader_big.png'))

        self.config = {}
        self._init_config()

        self.height = QApplication.primaryScreen().size().height()
        self.left_bar_width = 50
        self.left_width = round(
            (QApplication.primaryScreen().size().width() - self.left_bar_width) * 0.17,
            0)
        self.right_width = round(
            (QApplication.primaryScreen().size().width() - self.left_bar_width) * 0.83,
            0)

        self.dragPos = QPoint()
        self.bubble = BubbleLabel()

        self.title_bar = TitleBar(self)
        self.setContentsMargins(0, 0, 0, 0)

        self.threadpool = QThreadPool()
        self.ydl = YoutubeDLP()
        # One pipeline: single videos, playlists and pasted URLs all go through the queue
        self.queue_manager = QueueManager(self.ydl.download_video, prepare=self._pass_config,
                                          store_path=QUEUE_FILE, pool=self.threadpool, parent=self)
        self.queue_manager.load()
        self._single_item_id = None  # item started with "Download Current Video" (its own bar)

        self.setObjectName(u"main_window")

        self.setWindowTitle("Youtube Downloader")
        self.setMaximumWidth(QApplication.primaryScreen().size().width())

        self.central_widget = CenterWidget()
        self.setCentralWidget(self.central_widget)

        self.main_layout = QVBoxLayout(self.central_widget)

        self.app_layout = QHBoxLayout()
        self.app_layout.setContentsMargins(0, 10, 0, 10)
        self.main_layout.addWidget(self.title_bar)
        self.main_layout.addLayout(self.app_layout)
        self.setLayout(self.main_layout)
        self.main_layout.setSpacing(0)
        self.main_layout.setContentsMargins(0, 0, 0, 0)

        self.settings_widget = SettingsWidget(parent=self)
        self.settings_widget.setObjectName(u"settings_widget")

        self.left_widget = LeftWidget(parent=self)
        self.left_widget.setObjectName(u"left_widget")

        self.right_widget = RightWidget(parent=self)

        self.queue_manager.item_progress.connect(self._item_progress_update)
        self.queue_manager.running_changed.connect(self._queue_running_changed)
        self.queue_manager.queue_finished.connect(self._queue_finished)

        self.left_menu_frame = LeftMenu(parent=self)
        self.app_layout.addWidget(self.left_menu_frame)
        self.app_layout.addWidget(self.left_widget)
        self.app_layout.addWidget(self.settings_widget)
        self.app_layout.addWidget(self.right_widget)

        self.app_layout.setAlignment(Qt.AlignLeft)

        with open(f"src/themes/{self.config['theme'][0]}.qss", "r", encoding="utf-8") as _:
            stylesheet = _.read()
        self.setStyleSheet(stylesheet)
        self.setWindowFlags(Qt.FramelessWindowHint)

        self.showMaximized()

    def _init_config(self):
        if not isfile("src/config/config.json"):
            self.config = {
                "download_location": (clean_path(expanduser("~/Downloads")), True),
                "theme": ("Dark", False),
                "accent": ("Red", False),
                "ffmpeg_location": ("3rd/ffmpeg.exe", True),
            }
            if not isdir("src/config"):
                mkdir("src/config")
            with open("src/config/config.json", "w", encoding="utf-8") as _:
                dump(self.config, _, indent=4)
        else:
            with open("src/config/config.json", "r", encoding="utf-8") as _:
                self.config = load(_)

    def update_config(self, key: str, value, youtube: bool):
        self.config[key] = (value, youtube)
        if youtube:
            self.ydl.update_dl_ops(key, value)
        with open("src/config/config.json", "w", encoding="utf-8") as _:
            dump(self.config, _, indent=4)

    def toggleMaximizeRestore(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def toggle_settings(self):
        if self.settings_widget.width() != 0:
            self.settings_widget.setMinimumWidth(0)
            self.settings_widget.setMaximumWidth(0)
            self.left_widget.setMaximumWidth(0)
            self.left_widget.setMinimumWidth(0)
            self.right_widget.setMaximumWidth(self.right_width + self.left_width)
            self.right_widget.setMinimumWidth(self.right_width + self.left_width)
            self.central_widget.setMaximumWidth(QApplication.primaryScreen().size().width())
            self.central_widget.setMinimumWidth(QApplication.primaryScreen().size().width())
            self.setMaximumWidth(QApplication.primaryScreen().size().width())
            self.setMinimumWidth(QApplication.primaryScreen().size().width())
            self.animation = QPropertyAnimation(self.webview, b"maximumWidth")
            self.animation.setDuration(400)
            self.animation.setStartValue(0)
            self.animation.setEndValue(QApplication.primaryScreen().size().width())
            self.animation.setEasingCurve(QEasingCurve.BezierSpline)
            self.animation.start()
        else:
            self.webview.setMaximumWidth(0)
            self.webview.setMinimumWidth(0)
            self.setMaximumWidth(QApplication.primaryScreen().size().width())
            self.setMinimumWidth(QApplication.primaryScreen().size().width())
            self.left_widget.setMaximumWidth(0)
            self.left_widget.setMinimumWidth(0)
            self.right_widget.setMaximumWidth(0)
            self.right_widget.setMinimumWidth(0)
            self.animation = QPropertyAnimation(self.settings_widget, b"minimumWidth")
            self.animation.setDuration(500)
            self.animation.setStartValue(0)
            self.animation.setEndValue(self.right_width + self.left_width)
            self.animation.setEasingCurve(QEasingCurve.InOutQuart)
            self.animation.start()

        self.save_settings()

    def save_settings(self):
        """save_settings
        """
        with open("src/ytb/yt-dlp_options.json", "r", encoding="utf-8") as _:
            opt = load(_)
        for key, value in opt.items():
            try:
                if value["type"] in ("bool", "dropdown"):
                    if key not in self.config:
                        if str(self.findChild(QComboBox, f"{key}_line_edit").currentText()) != value["default"]:
                            self.update_config(key, self.findChild(QComboBox, f"{key}_line_edit").currentText(), True)
                    elif str(self.findChild(QComboBox, f"{key}_line_edit").currentText()) != self.config[key]:
                        self.update_config(key, self.findChild(QComboBox, f"{key}_line_edit").currentText(), True)
            except AttributeError:
                pass
            try:
                if value["type"] in ("filepath", "dirpath"):
                    if key not in self.config:
                        if self.findChild(QPushButton, f"{key}_line_edit").text() not in (value["default"], "", "Click to set location"):
                            self.update_config(key, self.findChild(QPushButton, f"{key}_line_edit").text(), True)
                    elif self.findChild(QPushButton, f"{key}_line_edit").text() != self.config[key]:
                        self.update_config(key, self.findChild(QPushButton, f"{key}_line_edit").text(), True)
                elif value["type"] not in ("bool", "dropdown"):
                    if key not in self.config:
                        if self.findChild(QLineEdit, f"{key}_line_edit").text() not in (value["default"], ""):
                            setting = int(self.findChild(QLineEdit, f"{key}_line_edit").text().strip()) if value["type"] == "int" else self.findChild(QLineEdit, f"{key}_line_edit").text().strip()
                            self.update_config(key, setting, True)
                    elif self.findChild(QLineEdit, f"{key}_line_edit").text() != self.config[key]:
                        self.update_config(key, self.findChild(QLineEdit, f"{key}_line_edit").text(), True)
            except AttributeError:
                pass

    def toggle_downloads(self):
        if self.left_widget.width() != 0:
            self.left_widget.setMinimumWidth(0)
            self.central_widget.setMaximumWidth(QApplication.primaryScreen().size().width())
            self.central_widget.setMinimumWidth(QApplication.primaryScreen().size().width())
            self.setMaximumWidth(QApplication.primaryScreen().size().width())
            self.setMinimumWidth(QApplication.primaryScreen().size().width())

            self.animation = QPropertyAnimation(self.left_widget, b"maximumWidth")
            self.animation.setDuration(500)
            self.animation.setStartValue(self.left_widget.width())
            self.animation.setEndValue(0)
            self.animation.setEasingCurve(QEasingCurve.InOutQuart)
            self.animation.start()

            self.animation.finished.connect(self._restore_youtube1)

        else:
            self.settings_widget.setMinimumWidth(0)
            self.settings_widget.setMaximumWidth(0)
            self.animation = QPropertyAnimation(self.left_widget, b"minimumWidth")
            self.animation.setDuration(500)
            self.animation.setStartValue(0)
            self.animation.setEndValue(self.left_width)
            self.animation.setEasingCurve(QEasingCurve.InOutQuart)
            self.animation.start()
            self.animation.finished.connect(self._restore_youtube2)
        self.save_settings()

    def _restore_youtube1(self):
        self.right_widget.setMaximumWidth(self.right_width + self.left_width)
        self.right_widget.setMinimumWidth(self.right_width + self.left_width)

        self.webview.setMaximumWidth(self.right_width + self.left_width)
        self.webview.setMinimumWidth(self.right_width + self.left_width)

    def _restore_youtube2(self):
        self.webview.setMaximumWidth(self.right_width)
        self.webview.setMinimumWidth(self.right_width)

        self.right_widget.setMaximumWidth(self.right_width)
        self.right_widget.setMinimumWidth(self.right_width)

    def _download_queue(self):
        """'Download Queue' starts the queue; while it runs the button pauses it."""
        manager = self.queue_manager
        if manager.running:
            manager.pause()
            return
        if not manager.items():
            self.bubble.setText("Queue is empty")
            self.bubble.show()
        elif not manager.start():
            self.bubble.setText("Everything in the queue is already downloaded")
            self.bubble.show()
        else:
            bar = self.left_widget.loading_bar_queue
            bar.show()
            bar.setTextVisible(True)
            self._update_queue_bar()

    def _queue_running_changed(self, running: bool):
        self.left_widget.set_queue_running(running)
        if running:
            self.left_widget.loading_bar_queue.show()
            self._update_queue_bar()

    def _queue_finished(self, done: int, failed: int):
        bar = self.left_widget.loading_bar_queue
        bar.setTextVisible(True)
        bar.setValue(100)
        bar.setFormat(f"Done, {failed} failed" if failed else "Done")
        if done + failed > 1 or failed:
            self.bubble.setText(f"Queue finished: {done} done, {failed} failed" if failed
                                else f"Queue finished: {done} done")
            self.bubble.show()

    def _update_queue_bar(self, state: dict = None):
        """Queue bar: items finished / items and the overall percent; the running item in the tooltip."""
        bar = self.left_widget.loading_bar_queue
        finished, total, percent = self.queue_manager.overall_progress()
        bar.setTextVisible(True)
        bar.setValue(int(percent))
        bar.setFormat(f"{finished}/{total} · {int(percent)} %")
        item = self.queue_manager.find(self.queue_manager.current_id or "")
        if item is not None and state is not None:
            bar.setToolTip(f"{item.title or item.url}\n{self._progress_details(state)}")

    def _pass_config(self):
        self.ydl.apply_preset(self.config.get('preset', (DEFAULT_PRESET, False))[0])
        for key, value in self.config.items():
            if value[1]:
                try:
                    self.ydl.update_dl_ops(key, int(value[0]))
                except ValueError:
                    self.ydl.update_dl_ops(key, value[0])

    def _download_single_video(self):
        """'Download Current Video': the video goes to the top of the queue and starts now."""
        url = self._get_current_url()
        if url in ("", "about:blank", "https://www.youtube.com/") or "https://www.youtube.com/feed/" in url:
            self.bubble.setText("Please select a video")
            self.bubble.show()
        elif not self.ydl.check_if_url_is_playlist(url):
            item = self.queue_manager.download_now(url, clean_page_title(self._get_title_of_current_url()))
            self._single_item_id = item.id
            bar = self.left_widget.loading_bar_single
            bar.show()
            bar.setTextVisible(True)
            bar.setFormat("Starting...")
            bar.setValue(0)
        else:
            self.bubble.setText("URL is a playlist")
            self.bubble.show()

    def _download_playlist(self):
        """Read the playlist of the current page and add its videos to the download queue."""
        url = self._get_current_url()
        if url == "https://www.youtube.com/":
            self.bubble.setText("URL is not a YouTube playlist")
            self.bubble.show()
        elif self.ydl.check_if_url_is_playlist(url):
            bar = self.left_widget.loading_bar_playlist
            bar.show()
            bar.setTextVisible(True)
            bar.setFormat("Reading...")
            bar.setValue(0)
            self.playlist_worker = Worker(
                self.ydl.get_playlist_entries,
                url,
                progress=False,
                console=False,
            )
            self.playlist_worker.signals.result.connect(self._playlist_loaded)
            self.playlist_worker.signals.error.connect(self._playlist_failed)
            self.threadpool.start(self.playlist_worker)
        else:
            self.bubble.setText("URL is not a playlist")
            self.bubble.show()

    def _playlist_loaded(self, entries):
        added = self.queue_manager.add_entries(entries)
        bar = self.left_widget.loading_bar_playlist
        bar.setTextVisible(True)
        bar.setValue(100)
        bar.setFormat(f"{added} added")
        self.bubble.setText(f"{added} of {len(entries)} playlist videos added to the queue")
        self.bubble.show()

    def _playlist_failed(self, error):
        bar = self.left_widget.loading_bar_playlist
        bar.setTextVisible(True)
        bar.setFormat("Failed (see log)")

    def _get_current_url(self):
        return self.webview.url().toString().strip()

    def _get_title_of_current_url(self):
        return self.webview.title()

    @staticmethod
    def _progress_details(state: dict) -> str:
        """'62.4 % · video 1/2 · 30.1 / 48.2 MB · 3.4 MB/s · 0:05 left'"""
        parts = (format_percent(state.get('percent')), state.get('stage'), progress_text(state), state.get('error'))
        return " · ".join(part for part in parts if part)

    END_TEXT = {DONE: "Done", FAILED: "Failed (see log)", PAUSED: "Paused", CANCELLED: "Cancelled", WAITING: "Waiting"}

    def _item_progress_update(self, item_id: str, state: dict):
        """The single-video bar shows its item: exact percent, the postprocessing stage
        ('merging') or how it ended; the queue bar the whole queue. Details in the tooltips."""
        if self.queue_manager.running or state.get('status') in (DONE, FAILED):
            self._update_queue_bar(state)
        if item_id != self._single_item_id:
            return
        bar = self.left_widget.loading_bar_single
        bar.setTextVisible(True)
        status = state.get('status')
        if status in self.END_TEXT:
            if status == DONE:
                bar.setValue(100)
            bar.setFormat(self.END_TEXT[status])
        elif status == PROCESSING:
            bar.setValue(100)
            bar.setFormat(state.get('stage') or "processing")
        elif state.get('percent') is not None:
            bar.setValue(int(state['percent']))
            bar.setFormat(format_percent(state['percent']))
        bar.setToolTip(self._progress_details(state))
    def back_button_clicked(self):
        if self.settings_widget.width() != 0:
            self.toggle_settings()
        elif self.left_widget.width() != 0:
            self.toggle_downloads()
        else:
            self.webview.back()

    # def onCookieAdded(self, cookie):  # for cookies
    #     for c in self.cookies:
    #         if c.hasSameIdentifier(cookie):
    #             return
    #     self.cookies.append(QNetworkCookie(cookie))
    #     self.toJson()

    # def toJson(self):  # for cookies
    #     cookies_list_info = []
    #     for c in self.cookies:
    #         data = {"name": bytearray(c.name()).decode(), "domain": c.domain(), "value": bytearray(c.value()).decode(),
    #                 "path": c.path(), "expirationDate": c.expirationDate().toString(Qt.ISODate), "secure": c.isSecure(),
    #                 "httponly": c.isHttpOnly()}
    #         cookies_list_info.append(data)

    def clear_cache_clicked(self):
        self.webview.page().profile().clearHttpCache()
        self.webview.page().profile().clearAllVisitedLinks()
        self.webview.page().profile().cookieStore().deleteAllCookies()
        self.webview.setUrl(QUrl(f"https://www.youtube.com/?theme={self.config['theme'][0].lower()}&themeRefresh=1"))
        self.reload_page()
        if self.config['theme'][0] == "Dark":
            self.change_theme(self.config['theme'][0])

    def toggle_dark_mode(self):
        if self.config['theme'][0] == "Dark":
            self.config['theme'] = ("Light", False)
        elif self.config['theme'][0] == "Light":
            self.config['theme'] = ("Dark", False)
        self.change_theme(self.config['theme'][0])
        self.right_widget.dark_mode_yt(self.webview)

    def reload_page(self):
        self.webview.page().triggerAction(QWebEnginePage.ReloadAndBypassCache)

    def change_theme(self, theme: str):
        if self.settings_widget.theme_combo is not None:
            self.settings_widget.theme_combo.setCurrentText(theme)
        with open(f"src/themes/{theme}.qss", "r", encoding="utf-8") as _:
            stylesheet = _.read()
        if f"	color: {self.config['accent'][0].lower()};" not in stylesheet:
            self.config['theme'] = [theme, False]
            self.change_accent(self.config['accent'][0])
        else:
            self.setStyleSheet(stylesheet)

    def change_accent(self, accent: str):
        with open(f"src/themes/{self.config['theme'][0]}.qss", "r", encoding="utf-8") as _:
            stylesheet = _.read()

        for acc in findall(ACCENT, stylesheet):
            if acc not in ("	color: white;", "	color: black;", "	color: transparent;"):
                stylesheet = stylesheet.replace(acc, f"	color: {accent.lower()};")
                break
        with open(f"src/themes/{self.config['theme'][0]}.qss", "w", encoding="utf-8") as _:
            _.write(stylesheet)
        for svg in listdir("src/images/icons"):
            if svg.endswith("_hover.svg"):
                with open(f"src/images/icons/{svg}", "r", encoding="utf-8") as _:
                    svg_data = _.read()
                svg_data = sub(SVG_FILL, f' fill="{accent.lower()}" ', svg_data)
                with open(f"src/images/icons/{svg}", "w", encoding="utf-8") as _:
                    _.write(svg_data)
        self.setStyleSheet(stylesheet)

    def change_download_location(self, location: str):
        pass

    def closeEvent(self, event):
        # a running download stops (its .part file stays) and comes back as waiting next time
        self.queue_manager.shutdown()
        super().closeEvent(event)

    def close(self):
        self.webpage.deleteLater()
        super().close()

if __name__ == "__main__":
    app = QApplication([])
    window = YoutubeDownloader()
    app.exec()
