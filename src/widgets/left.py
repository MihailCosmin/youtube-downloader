from regex import search
from regex import findall
from regex import V1

from pyperclip import copy as clipboard_copy
from pyperclip import paste as clipboard_paste

from PySide6.QtWidgets import QWidget
from PySide6 import QtWidgets
from PySide6 import QtCore

from utils.format import format_button
from utils.format import format_loading_bar

from downloads.progress import CANCELLED, DONE, DOWNLOADING, FAILED, PAUSED, PROCESSING, WAITING
from downloads.progress import format_percent
from downloads.queue import clean_page_title

class LeftWidget(QWidget):
    """_summary_

    Args:
        QWidget (_type_): _description_
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        self.left_layout = QtWidgets.QGridLayout()
        self.left_layout.setObjectName(u"left_layout")

        self.setLayout(self.left_layout)

        self.left_layout.setAlignment(QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        self.left_layout.setContentsMargins(5, 5, 5, 5)

        self.setMinimumWidth(self.parent.left_width)
        self.setMaximumWidth(self.parent.left_width)

        self.button1 = QtWidgets.QPushButton("Download Current Video")
        self.button1.setMinimumWidth(self.parent.left_width - 10)
        self.button2 = QtWidgets.QPushButton("Add Video to Queue")
        self.button3 = QtWidgets.QPushButton("Download Playlist")
        self.button4 = QtWidgets.QPushButton("Download Queue")
        self.button1 = format_button(self.button1, self.parent.left_width * 0.6)
        self.button2 = format_button(self.button2, self.parent.left_width * 0.6)
        self.button3 = format_button(self.button3, self.parent.left_width * 0.6)
        self.button4 = format_button(self.button4, self.parent.left_width * 0.6)

        self.button1.setObjectName(u"button1")
        self.button2.setObjectName(u"button2")
        self.button3.setObjectName(u"button3")
        self.button4.setObjectName(u"button4")

        self.queue_label = QtWidgets.QLabel("Download Queue")

        self.loading_bar_single = QtWidgets.QProgressBar()
        self.loading_bar_playlist = QtWidgets.QProgressBar()
        self.loading_bar_queue = QtWidgets.QProgressBar()
        
        # TODO: Delete format_loading_bar function and use qss
        self.loading_bar_single = format_loading_bar(self.loading_bar_single, width=self.parent.left_width * 0.35)
        self.loading_bar_playlist = format_loading_bar(self.loading_bar_playlist, width=self.parent.left_width * 0.35)
        self.loading_bar_queue = format_loading_bar(self.loading_bar_queue, width=self.parent.left_width * 0.35)

        self._create_video_queue_widget()
        self._connect_queue_model()

        self.left_layout.addWidget(self.button1, 1, 0, QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)

        self.left_layout.addWidget(self.loading_bar_single, 1, 1, 1, 4, QtCore.Qt.AlignCenter | QtCore.Qt.AlignRight)
        self.left_layout.addWidget(self.loading_bar_playlist, 2, 1, 1, 4, QtCore.Qt.AlignCenter | QtCore.Qt.AlignRight)
        self.left_layout.addWidget(self.loading_bar_queue, 6, 1, 1, 4, QtCore.Qt.AlignCenter | QtCore.Qt.AlignRight)

        self.left_layout.addWidget(self.button3, 2, 0, QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        self.left_layout.addWidget(self.button2, 3, 0, QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        self.left_layout.addWidget(self.button4, 6, 0, QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        self.left_layout.addWidget(self.queue_label, 4, 0, QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)

        self.button1.clicked.connect(self.parent._download_single_video)
        self.button2.clicked.connect(lambda: self._add_current_url_to_queue())
        self.button3.clicked.connect(self.parent._download_playlist)
        self.button4.clicked.connect(self.parent._download_queue)
        self.loading_bar_single.hide()
        self.loading_bar_playlist.hide()
        self.loading_bar_queue.hide()

    def _create_video_queue_widget(self, ):
        self.checklists_widget = QtWidgets.QWidget()
        self.checklists_layout = QtWidgets.QVBoxLayout()
        self.checklists_widget.setObjectName(u"checklists_widget")
        self.checklists_layout.setStretch(0, 9)
        self.checklists_layout.setAlignment(QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        self.checklists_widget.setLayout(self.checklists_layout)

        self.checklists_widget.setFixedWidth(self.parent.left_width)

        self.checklists_scroll = QtWidgets.QScrollArea()
        self.checklists_scroll.setObjectName(u"checklists_scroll")
        self.checklists_scroll.setWidget(self.checklists_widget)
        self.checklists_scroll.setWidgetResizable(True)
        self.checklists_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.checklists_scroll.setFixedHeight(self.parent.height * 0.85 - 30 * 4 - 10)
        self.checklists_scroll.setFixedWidth(self.parent.left_width * 0.95)
        self.left_layout.addWidget(self.checklists_scroll, 5, 0, QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        
        # queue connect right click
        self.checklists_scroll.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.checklists_scroll.customContextMenuRequested.connect(self._queue_right_click_menu)

    def _queue_right_click_menu(self, pos):
        menu = QtWidgets.QMenu()
        paste_action = menu.addAction("Paste URL(s)")
        action = menu.exec_(self.checklists_scroll.mapToGlobal(pos))
        if action == paste_action:
            paste = clipboard_paste().replace("\n", " ")
            single_url_regex = r"https[-:/a-zA-Z0-9\.\-\?\&\=\_]*"
            if paste.count("https") > 1:
                for url in findall(single_url_regex, paste, V1):
                    if "http" in url and "youtube" in url:
                        self.parent.queue_manager.add(url)
            elif "http" in paste and "youtube" in paste:
                self._add_current_url_to_queue(paste.strip())

    # -- queue list (one button per DownloadItem of the QueueModel; UI3 replaces it with a QListView)
    STATUS_TEXT = {
        WAITING: "[waiting]",
        DONE: "[done]",
        FAILED: "[failed]",
        PAUSED: "[paused]",
        CANCELLED: "[cancelled]",
    }

    def _connect_queue_model(self):
        model = self.parent.queue_manager.model
        for signal in (model.rowsInserted, model.rowsRemoved, model.rowsMoved, model.modelReset):
            signal.connect(self._rebuild_queue_buttons)
        model.dataChanged.connect(self._queue_data_changed)
        self._rebuild_queue_buttons()

    def _queue_buttons(self):
        buttons = []
        for i in range(self.checklists_layout.count()):
            widget = self.checklists_layout.itemAt(i).widget()
            if widget is not None:
                buttons.append(widget)
        return buttons

    def _rebuild_queue_buttons(self, *args):
        for button in self._queue_buttons():
            self.checklists_layout.removeWidget(button)
            button.deleteLater()
        for item in self.parent.queue_manager.items():
            button = QtWidgets.QPushButton()
            button.setProperty("item_id", item.id)
            button.setLayoutDirection(QtCore.Qt.LeftToRight)
            button.setStyleSheet("QPushButton {background-color: transparent;}")
            button.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
            button.customContextMenuRequested.connect(self._queue_button_right_click_menu)
            self._set_button_text(button, item)
            self.checklists_layout.addWidget(button)

    def _queue_data_changed(self, top_left, bottom_right, roles=None):
        model = self.parent.queue_manager.model
        changed = {model.item(row).id: model.item(row) for row in range(top_left.row(), bottom_right.row() + 1)}
        for button in self._queue_buttons():
            item = changed.get(button.property("item_id"))
            if item is not None:
                self._set_button_text(button, item)

    def _set_button_text(self, button, item):
        if item.status == DOWNLOADING:
            prefix = f"[{format_percent(item.percent) or item.stage or 'downloading'}]"
        elif item.status == PROCESSING:
            prefix = f"[{item.stage or 'processing'}]"
        else:
            prefix = self.STATUS_TEXT.get(item.status, "")
        button.setText(f"{prefix} {item.title or item.url}".strip())
        tooltip = f"{item.title}\n{item.url}" if item.title else item.url
        if item.status == FAILED and item.error:
            tooltip += f"\n{item.error}"
        button.setToolTip(tooltip)

    def set_queue_running(self, running: bool):
        self.button4.setText("Pause Queue" if running else "Download Queue")

    def _add_current_url_to_queue(self, url: str = None, title: str = None):
        manager = self.parent.queue_manager
        if not url:
            url = self.parent._get_current_url()
            if not url or url == "about:blank" or url == "https://www.youtube.com/" \
                    or "https://www.youtube.com/feed/" in url:
                return
            title = title or clean_page_title(self.parent._get_title_of_current_url())
        if manager.add(url, title or "") is None:
            self.parent.bubble.setText("Already in the queue")
            self.parent.bubble.show()

    def _queue_button_right_click_menu(self, pos):
        button = self.sender()
        manager = self.parent.queue_manager
        item_id = button.property("item_id")
        item = manager.find(item_id)
        if item is None:
            return
        button_menu = QtWidgets.QMenu()
        button_menu.setObjectName(u"button_menu")

        # Could not figure out how to add this styling in the qss, so I did it here
        # I think it's not even possible, because the menu is created dynamically
        if self.parent.config["theme"][0] == "dark":
            button_menu.setStyleSheet(
                f"""QMenu {{background-color: rgb(38, 38, 38); border: 1px solid rgb(38, 38, 38);text-align: left;color: white;padding: 5px;padding-left: 20px;padding-right: 20px;}}
                QMenu::item {{background-color: rgb(38, 38, 38); border: 1px solid rgb(38, 38, 38);text-align: left;color: white;}}
                QMenu::item:selected {{background-color: rgb(38, 38, 38); border: 1px solid rgb(38, 38, 38);text-align: left;color: {self.parent.config['accent'][0]};}}
                """
            )
        else:
            button_menu.setStyleSheet(
                f"""QMenu {{background-color: rgb(255, 255, 255); border: 1px solid rgb(255, 255, 255);text-align: left;color: black;padding: 5px;padding-left: 20px;padding-right: 20px;}}
                QMenu::item {{background-color: rgb(255, 255, 255); border: 1px solid rgb(255, 255, 255);text-align: left;color: black;}}
                QMenu::item:selected {{background-color: rgb(255, 255, 255); border: 1px solid rgb(255, 255, 255);text-align: left;color: {self.parent.config['accent'][0]};}}
                """
            )
        actions = {}
        running = item_id == manager.current_id
        if running or item.status == WAITING:
            actions[button_menu.addAction("Pause")] = lambda: manager.pause_item(item_id)
        if running or item.status in (WAITING, PAUSED):
            actions[button_menu.addAction("Cancel")] = lambda: manager.cancel_item(item_id)
        if item.status == PAUSED:
            actions[button_menu.addAction("Resume")] = lambda: manager.resume(item_id)
        if item.status in (FAILED, CANCELLED, DONE) and not running:
            label = "Download again" if item.status == DONE else "Retry"
            actions[button_menu.addAction(label)] = lambda: manager.retry(item_id)
        if not running:
            actions[button_menu.addAction("Download now")] = lambda: manager.download_now(item.url, item.title)
        button_menu.addSeparator()
        actions[button_menu.addAction("Move up")] = lambda: manager.move_up(item_id)
        actions[button_menu.addAction("Move down")] = lambda: manager.move_down(item_id)
        actions[button_menu.addAction("Remove")] = lambda: manager.remove(item_id)
        actions[button_menu.addAction("Copy URL")] = lambda: clipboard_copy(item.url)
        action = button_menu.exec_(button.mapToGlobal(pos))
        if action in actions:
            actions[action]()
