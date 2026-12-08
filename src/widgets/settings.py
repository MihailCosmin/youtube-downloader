from json import load

from PySide6 import QtWidgets
from PySide6 import QtCore

from utils.common import clean_path
from ytb.presets import PRESETS, FLAT, DEFAULT_PRESET, DEFAULT_VIDEO, DEFAULT_AUDIO, preset_type


class SettingsPage(QtWidgets.QScrollArea):
    """The settings widget in a scroll area: a small window scrolls the page instead of
    forcing the window wider or clipping it."""

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.setObjectName(u"settings_page")
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.setWidget(settings)


class SettingsWidget(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__()
        self.parent = parent

        self.settings_layout = QtWidgets.QHBoxLayout()
        self.setLayout(self.settings_layout)

        self.line1 = LineWidget()
        self.line2 = LineWidget()
        self.line3 = LineWidget()
        self.line4 = LineWidget()
        self.line5 = LineWidget()

        self.settings_layout1 = QtWidgets.QVBoxLayout()
        self.settings_layout2 = QtWidgets.QGridLayout()
        self.settings_layout3 = QtWidgets.QGridLayout()

        # three columns that share the width equally, whatever the window size
        self.settings_layout.addLayout(self.settings_layout1, 1)
        self.settings_layout.addLayout(self.settings_layout2, 1)
        self.settings_layout.addLayout(self.settings_layout3, 1)

        self.settings_layout.setSpacing(20)

        self._settings_widget1()
        self._settings_widget2()
        self._settings_widget3()

    def _settings_widget1(self):
        self.settings_layout1.setSpacing(20)

        self.appearance_label = QtWidgets.QLabel("Appearance")
        self.settings_widget1_1 = QtWidgets.QWidget()
        self.settings_layout1_1 = QtWidgets.QGridLayout(self.settings_widget1_1)
        self.download_label = QtWidgets.QLabel("Download")
        self.settings_widget1_2 = QtWidgets.QWidget()
        self.settings_layout1_2 = QtWidgets.QGridLayout(self.settings_widget1_2)
        self.ydl_options_basic = QtWidgets.QLabel("Basic")
        self.settings_widget1_3 = QtWidgets.QWidget()
        self.settings_widget1_3.setObjectName("settings_widget1_3")

        self.settings_layout1_3 = QtWidgets.QGridLayout(self.settings_widget1_3)

        self.settings_layout1.addWidget(self.settings_widget1_1)
        self.settings_layout1.addWidget(self.settings_widget1_2)

        self.settings_layout1_1.addWidget(self.appearance_label, 0, 0, 1, 2, QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        self.settings_layout1_1.addWidget(self.line1, 1, 0, 1, 10)

        self.settings_layout1_2.addWidget(self.download_label, 0, 0, 1, 10, QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        self.settings_layout1_2.addWidget(self.line2, 1, 0, 1, 20)

        self.settings_layout1_3.addWidget(self.ydl_options_basic, 0, 0, 1, 2, QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        self.settings_layout1_3.addWidget(self.line3, 1, 0, 1, 10)

        self.theme_label = QtWidgets.QLabel("Theme")
        self.theme_label.setObjectName(u"theme_label")
        self.theme_combo = QtWidgets.QComboBox()
        self.theme_combo.setObjectName(u"theme_combo")

        self.theme_combo.addItem("Dark")
        self.theme_combo.addItem("Light")
        self.theme_combo.setCurrentText(self.parent.config['theme'][0])

        self.settings_layout1_1.addWidget(self.theme_label, 2, 0, 1, 1, QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        self.settings_layout1_1.addWidget(self.theme_combo, 2, 1, 1, 1, QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        self.settings_layout1_1.setAlignment(QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)

        self.theme_combo.currentTextChanged.connect(
            lambda: self._change_setting(
                "change_theme",
                "theme",
                self.theme_combo.currentText()
            )
        )

        self.accent_label = QtWidgets.QLabel("Accent Color")
        self.accent_label.setObjectName(u"accent_label")
        self.accent_combo = QtWidgets.QComboBox()
        self.accent_combo.setObjectName(u"accent_combo")
        self.accent_combo.addItem("Blue")
        self.accent_combo.addItem("Red")
        self.accent_combo.addItem("Green")
        self.accent_combo.addItem("Yellow")
        self.accent_combo.addItem("Orange")
        self.accent_combo.addItem("Purple")
        self.accent_combo.addItem("Pink")
        self.accent_combo.setCurrentText(self.parent.config["accent"][0])

        self.settings_layout1_1.addWidget(self.accent_label, 3, 0, 1, 1, QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        self.settings_layout1_1.addWidget(self.accent_combo, 3, 1, 1, 1, QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)

        self.accent_combo.currentTextChanged.connect(
            lambda: self._change_setting(
                "change_accent",
                "accent",
                self.accent_combo.currentText()
            )
        )

        self.download_location_label = QtWidgets.QLabel("Download Location")
        self.download_location_label.setWordWrap(True)
        self.download_location_label.setObjectName(u"download_location_label")
        self.download_location = QtWidgets.QLineEdit()
        self.download_location.setObjectName(u"download_location")

        self.download_location.setMinimumWidth(self._chars(10))
        self.download_location.setReadOnly(True)

        self.download_location_button = QtWidgets.QPushButton(" . . . ")
        self.download_location_button.setObjectName(u"download_location_button")

        self.download_location_button.clicked.connect(self._set_download_location)

        self.settings_layout1_2.addWidget(self.download_location_label, 2, 0, 1, 2, QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        self.settings_layout1_2.addWidget(self.download_location, 2, 2, 1, 6, QtCore.Qt.AlignTop)
        self.settings_layout1_2.addWidget(self.download_location_button, 2, 8, 1, 2, QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        for column in range(2, 8):  # the path field takes the free width
            self.settings_layout1_2.setColumnStretch(column, 1)

        self._init_basic()

    def _chars(self, count: int) -> int:
        """Width of `count` average characters of the current font (sizes follow the font, not the screen)."""
        return self.fontMetrics().averageCharWidth() * count

    def _make_scroll(self, widget):
        scroll_area = QtWidgets.QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setWidget(widget)
        scroll_area.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)  # a small window scrolls instead of clipping
        scroll_area.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        scroll_area.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        return scroll_area

    # ------------------------------------------------------------------ basic
    def _init_basic(self):
        """Basic: choose Video or Audio."""
        self.current_preset = self.parent.config.get("preset", (DEFAULT_PRESET, False))[0]
        if self.current_preset not in FLAT:
            self.current_preset = DEFAULT_PRESET
        self._syncing_preset = False

        # the Basic panel takes all the height left under Appearance and Download
        self.settings_layout1.addWidget(self.settings_widget1_3, 1)
        self.settings_widget1_3.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Expanding)

        self.basic_label = QtWidgets.QLabel("Download as")
        self.basic_video_button = QtWidgets.QPushButton("Video")
        self.basic_audio_button = QtWidgets.QPushButton("Audio")
        for button in (self.basic_video_button, self.basic_audio_button):
            button.setCheckable(True)
            button.setMinimumHeight(30)
            button.setCursor(QtCore.Qt.PointingHandCursor)
        self.basic_group = QtWidgets.QButtonGroup(self)
        self.basic_group.setExclusive(True)
        self.basic_group.addButton(self.basic_video_button)
        self.basic_group.addButton(self.basic_audio_button)
        self.basic_video_button.clicked.connect(lambda: self._basic_type_changed("Video"))
        self.basic_audio_button.clicked.connect(lambda: self._basic_type_changed("Audio"))

        self.basic_hint = QtWidgets.QLabel("")
        self.basic_hint.setWordWrap(True)
        self.basic_hint.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.MinimumExpanding)
        self.basic_note = QtWidgets.QLabel("More formats and qualities are in the Advanced presets.")
        self.basic_note.setWordWrap(True)
        self.basic_note.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.MinimumExpanding)

        self.settings_layout1_3.setColumnStretch(0, 1)
        self.settings_layout1_3.setColumnStretch(1, 1)
        self.settings_layout1_3.setVerticalSpacing(10)
        self.settings_layout1_3.addWidget(self.basic_label, 2, 0, 1, 2, QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        self.settings_layout1_3.addWidget(self.basic_video_button, 3, 0)
        self.settings_layout1_3.addWidget(self.basic_audio_button, 3, 1)
        self.settings_layout1_3.addWidget(self.basic_hint, 4, 0, 1, 2, QtCore.Qt.AlignTop)
        self.settings_layout1_3.addWidget(self.basic_note, 5, 0, 1, 2, QtCore.Qt.AlignTop)
        self.settings_layout1_3.setRowStretch(6, 1)
        self._update_basic_hint()

    def _update_basic_hint(self):
        kind, _, name = self.current_preset.partition(": ")
        self.basic_hint.setText(f"Current: {name}")
        self.basic_video_button.setChecked(kind == "Video")
        self.basic_audio_button.setChecked(kind == "Audio")

    def _basic_type_changed(self, kind: str):
        if self._syncing_preset or preset_type(self.current_preset) == kind:
            return
        self._set_preset(DEFAULT_AUDIO if kind == "Audio" else DEFAULT_VIDEO)

    def _set_preset(self, preset_id: str, persist: bool = True):
        """Single place that changes the preset and keeps Basic and Advanced in sync."""
        if preset_id not in FLAT:
            return
        self._syncing_preset = True
        try:
            self.current_preset = preset_id
            if persist:
                self.parent.update_config("preset", preset_id, False)
            for i in range(self.preset_list.count()):
                if self.preset_list.item(i).data(QtCore.Qt.UserRole) == preset_id:
                    self.preset_list.setCurrentRow(i)
                    break
            self.preset_detail.setText(self._describe_preset(preset_id))
            self._update_basic_hint()
        finally:
            self._syncing_preset = False

    # --------------------------------------------------------------- advanced
    def _settings_widget2(self):
        """Advanced: many file presets for video and audio."""
        self.youtube_dl_label1 = QtWidgets.QLabel("Advanced - file presets")
        self.settings_widget2_1 = QtWidgets.QWidget()
        self.settings_widget2_1.setObjectName("settings_widget2_1")

        layout = QtWidgets.QVBoxLayout(self.settings_widget2_1)
        layout.setAlignment(QtCore.Qt.AlignTop)
        layout.addWidget(self.youtube_dl_label1, 0, QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        layout.addWidget(self.line4)

        self.preset_list = QtWidgets.QListWidget()
        self.preset_list.setObjectName("preset_list")
        for group, items in PRESETS.items():
            header = QtWidgets.QListWidgetItem(group)
            header.setFlags(QtCore.Qt.NoItemFlags)
            font = header.font()
            font.setBold(True)
            header.setFont(font)
            self.preset_list.addItem(header)
            for name in items:
                item = QtWidgets.QListWidgetItem("    " + name)
                item.setData(QtCore.Qt.UserRole, f"{group}: {name}")
                self.preset_list.addItem(item)
        self.preset_list.currentItemChanged.connect(self._preset_item_changed)
        layout.addWidget(self.preset_list, 1)

        self.preset_detail = QtWidgets.QLabel("")
        self.preset_detail.setWordWrap(True)
        self.preset_detail.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        layout.addWidget(self.preset_detail)

        self.settings_layout2.addWidget(self._make_scroll(self.settings_widget2_1))
        self._set_preset(self.current_preset, persist=False)

    def _preset_item_changed(self, item, _previous=None):
        if item is None or self._syncing_preset:
            return
        preset_id = item.data(QtCore.Qt.UserRole)
        if preset_id:
            self._set_preset(preset_id)

    @staticmethod
    def _describe_preset(preset_id: str) -> str:
        return "yt-dlp options: " + ", ".join(f"{k} = {v}" for k, v in FLAT[preset_id].items())

    # ----------------------------------------------------------------- expert
    def _settings_widget3(self):
        """Expert: every yt-dlp option, one search bar."""
        self.youtube_dl_label = QtWidgets.QLabel("Expert - all yt-dlp options")
        self.settings_widget3_1 = QtWidgets.QWidget()
        self.settings_widget3_1.setObjectName("settings_widget3_1")

        self.settings_layout3_1 = QtWidgets.QGridLayout(self.settings_widget3_1)
        self.settings_layout3.addWidget(self._make_scroll(self.settings_widget3_1))
        self.settings_layout3_1.addWidget(self.youtube_dl_label, 0, 0, 1, 2, QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        self.settings_layout3_1.addWidget(self.line5, 1, 0, 1, 10)

        with open("src/ytb/yt-dlp_options.json", "r", encoding="utf-8") as _:
            options = load(_)

        self.search_bar3 = QtWidgets.QLineEdit()
        self.search_bar3.setMinimumWidth(self._chars(14))
        self.search_bar3.setPlaceholderText("Filter settings...")
        self.search_bar3.textChanged.connect(lambda: self._filter_settings(self.settings_layout3_1, self.youtube_dl_label, self.search_bar3))
        self.settings_layout3_1.addWidget(self.search_bar3, 0, 2, 1, 8, QtCore.Qt.AlignTop)
        for column in range(2, 8):  # labels keep their width, the editors take the free width
            self.settings_layout3_1.setColumnStretch(column, 1)

        for index, (key, value) in enumerate(sorted(options.items(), key=lambda x: x[0])):
            if value["add"] != "False":
                self._create_setting(key, value, index, self.settings_widget3_1, self.settings_layout3_1)

        self.settings_layout3_1.addItem(QtWidgets.QSpacerItem(20, 40, QtWidgets.QSizePolicy.Minimum, QtWidgets.QSizePolicy.Expanding))

    def _set_download_location(self):
        location = QtWidgets.QFileDialog.getExistingDirectory(self, "Select Directory")
        self.download_location.setText(location)
        location = clean_path(location)
        self._change_setting(
            "change_download_location",
            "download_location",
            location,
            True
        )

    def _change_setting(self, func: str, key: str, value: str, youtube: bool = False):
        getattr(self.parent, func)(value)
        self.parent.update_config(key, value, youtube)

    @staticmethod
    def _filter_settings(layout: any, youtube_label: any, search_bar: any):
        for i in range(layout.count()):
            if layout.itemAt(i).widget() != youtube_label:
                if isinstance(layout.itemAt(i).widget(), QtWidgets.QLineEdit):
                    if search_bar.text().lower() in layout.itemAt(i).widget().objectName().lower():
                        layout.itemAt(i).widget().show()
                    elif layout.itemAt(i).widget() != search_bar:
                        layout.itemAt(i).widget().hide()
                if isinstance(layout.itemAt(i).widget(), QtWidgets.QComboBox):
                    if search_bar.text().lower() in layout.itemAt(i).widget().objectName().lower():
                        layout.itemAt(i).widget().show()
                    elif layout.itemAt(i).widget() != search_bar:
                        layout.itemAt(i).widget().hide()
                if isinstance(layout.itemAt(i).widget(), QtWidgets.QLabel):
                    if search_bar.text().lower() in layout.itemAt(i).widget().objectName().lower():
                        layout.itemAt(i).widget().show()
                    elif layout.itemAt(i).widget() != search_bar:
                        layout.itemAt(i).widget().hide()
                if isinstance(layout.itemAt(i).widget(), QtWidgets.QPushButton):
                    if search_bar.text().lower() in layout.itemAt(i).widget().objectName().lower():
                        layout.itemAt(i).widget().show()
                    elif layout.itemAt(i).widget() != search_bar:
                        layout.itemAt(i).widget().hide()

    def _create_setting(self, key: str, value: dict, index: int, widget: any, layout: any):
        browse_button = None
        label = QtWidgets.QLabel(key)
        label.setObjectName(f"{key}_label")
        label.setToolTip(value["description"])
        label.setWordWrap(True)
        label.setMinimumWidth(self._chars(12))

        label.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)

        layout.addWidget(label, index + 2, 0, 1, 2, QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)

        if value["type"] == "bool" or value["type"] == "dropdown":
            line_edit = QtWidgets.QComboBox()
            line_edit.setObjectName(f"{key}_line_edit")

            line_edit.setMinimumWidth(self._chars(14))
            if value["type"] == "dropdown":
                for option in value["values"]:
                    line_edit.addItem(option)
            else:
                line_edit.addItem("True")
                line_edit.addItem("False")
            if key in self.parent.config:
                line_edit.setCurrentText(str(self.parent.config[key][0]))
            else:
                line_edit.setCurrentText(value["default"])
        elif value["type"] in ("filepath", "dirpath"):
            line_edit = QtWidgets.QPushButton("")
            line_edit.setObjectName(f"{key}_line_edit")
            line_edit.setMinimumWidth(self._chars(14))
            if key in self.parent.config:
                line_edit.setText(self.parent.config[key][0])
                line_edit.setToolTip(self.parent.config[key][0])
            else:
                line_edit.setText(value["default"] if value["default"] not in ("None", "{}", "[]", None, "''") else "Click to set location")
                line_edit.setToolTip(value["default"] if value["default"] not in ("None", "{}", "[]", None, "''") else "Click to set location")
            line_edit.setMinimumHeight(20)
            line_edit.clicked.connect(lambda: self._browse_file(line_edit, key))
        else:
            line_edit = QtWidgets.QLineEdit()
            line_edit.setObjectName(f"{key}_line_edit")
            line_edit.setMinimumWidth(self._chars(14))
            if key in self.parent.config:
                line_edit.setText(str(self.parent.config[key][0]))
            else:
                line_edit.setText(value["default"] if value["default"] not in ("None", "{}", "[]", None, "''") else "")
        layout.addWidget(line_edit, index + 2, 2, 1, 6, QtCore.Qt.AlignTop)
        if browse_button:
            layout.addWidget(browse_button, index + 2, 8, 1, 1, QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)

    def _browse_file(self, line_edit: any, key: str):
        file = QtWidgets.QFileDialog.getOpenFileName(self, "Select File", line_edit.text(), "All Files (*)")
        if file[0]:
            line_edit.setText(file[0])
            line_edit.setToolTip(file[0])
            self._change_setting(
                "change_setting",
                key,
                file[0]
            )

class LineWidget(QtWidgets.QFrame):
    def __init__(self, parent=None):
        self.parent = parent
        super().__init__()
        self.setFrameShape(QtWidgets.QFrame.HLine)
        self.setFrameShadow(QtWidgets.QFrame.Sunken)
