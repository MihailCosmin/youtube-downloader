import re
import subprocess

import pytest
from PySide6.QtWidgets import QFrame, QPushButton

from themes import theme
from themes.theme import ACCENTS, IconTheme, accent_color, menu_qss, render_qss, tinted_icon
from widgets.downloads.delegate import RowColors

SETTINGS_ACCENTS = ["Blue", "Red", "Green", "Yellow", "Orange", "Purple", "Pink"]


@pytest.mark.parametrize("name", ["Dark", "Light"])
@pytest.mark.parametrize("accent", SETTINGS_ACCENTS)
def test_render_has_no_leftover_token_and_uses_accent(name, accent):
    qss = render_qss(name, accent)
    assert not re.search(r"\{\w+\}", qss)
    assert accent_color(accent) in qss
    assert "image:" not in qss


def test_dark_and_light_differ_and_accent_changes_only_accent():
    assert render_qss("Dark", "Red") != render_qss("Light", "Red")
    assert render_qss("Dark", "Red").replace(ACCENTS["red"], "X") == render_qss("Dark", "Blue").replace(ACCENTS["blue"], "X")


def test_unknown_accent_falls_back_to_red():
    assert accent_color("Magenta") == ACCENTS["red"]


def test_no_files_written(tmp_path):
    before = subprocess.run(["git", "status", "--porcelain", "src/themes", "src/images"], capture_output=True, text=True).stdout
    for a in SETTINGS_ACCENTS:
        render_qss("Dark", a)
    after = subprocess.run(["git", "status", "--porcelain", "src/themes", "src/images"], capture_output=True, text=True).stdout
    assert before == after


def test_tinted_icon_uses_given_colour(qapp):
    img = theme.tint_pixmap("exit", "#00ff00", 16).toImage()
    colours = {img.pixelColor(x, y).name() for x in range(img.width()) for y in range(img.height()) if img.pixelColor(x, y).alpha() > 250}
    assert colours == {"#00ff00"}
    assert not tinted_icon("dark_on", "red", 36).isNull()


def test_icon_buttons_follow_theme_and_hover(qapp):
    from PySide6.QtCore import QEvent
    root = QFrame()
    for name in IconTheme.ICONS:
        b = QPushButton(root)
        b.setObjectName(name)
    icons = IconTheme(root)
    icons.apply("Light", "Blue")
    b = root.findChild(QPushButton, "dark_mode")
    assert not b.icon().isNull()
    qapp.sendEvent(b, QEvent(QEvent.Enter))
    hover = b.icon().pixmap(36, 36).toImage()
    assert any(hover.pixelColor(x, 18).name() == accent_color("Blue") for x in range(hover.width()))
    qapp.sendEvent(b, QEvent(QEvent.Leave))
    assert not b.icon().isNull()


def test_row_colors_and_menu_follow_palette():
    dark, light = RowColors.for_theme(True, "Blue"), RowColors.for_theme(False, "Blue")
    assert dark.text.name() == "#ffffff" and light.text.name() == "#000000"
    assert dark.accent.name() == light.accent.name() == accent_color("Blue")
    assert accent_color("Green") in menu_qss("Dark", "Green")
    assert theme.LIGHT.surface in menu_qss("Light", "Green")


@pytest.mark.parametrize("name", ["Dark", "Light"])
def test_stylesheet_parses(qapp, name, capfd):
    w = QFrame()
    w.setStyleSheet(render_qss(name, "Blue"))
    w.ensurePolished()
    assert "Could not parse" not in capfd.readouterr().err
