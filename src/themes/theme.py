"""Theme: one QSS template with tokens, rendered in memory for Dark and Light.

Nothing is written to disk when the accent or the theme changes (a frozen exe cannot rewrite its
own files): the template is read once, ``{token}`` placeholders are replaced, and the SVG icons are
tinted in memory (QSvgRenderer -> QPixmap -> QIcon).
"""
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

THEMES_DIR = Path(__file__).resolve().parent
if not (THEMES_DIR / "template.qss").is_file():  # frozen exe: the app runs from its folder, like the other paths
    THEMES_DIR = Path("src/themes").resolve()
ICONS_DIR = THEMES_DIR.parent / "images" / "icons"
if not ICONS_DIR.is_dir():  # frozen: theme.py sits in lib/themes, the data files are under src/ next to the exe
    ICONS_DIR = Path("src/images/icons").resolve()

ACCENTS = {  # name -> colour; the settings combo offers these names
    "red": "#ff0000", "blue": "#1030ff", "green": "#2ecc71", "yellow": "#f1c40f",
    "orange": "#ff9800", "purple": "#a259ff", "pink": "#ff5fa2", "cyan": "#00bcd4",
    "white": "#ffffff", "black": "#000000", "grey": "#9e9e9e", "gray": "#9e9e9e",
}


@dataclass(frozen=True)
class Palette:
    """Colours of one theme; every field is a ``{token}`` of template.qss."""
    name: str
    text: str
    muted: str
    disabled: str
    window: str
    surface: str
    border_soft: str
    control: str
    control_hover: str
    border: str
    field: str
    bar: str
    rail: str
    rail_hover: str
    input: str
    input_border: str
    selected: str

    @property
    def is_dark(self) -> bool:
        return self.name == "Dark"


DARK = Palette(
    name="Dark", text="white", muted="rgb(154, 160, 170)", disabled="rgb(110, 116, 126)",
    window="rgb(2, 2, 2)", surface="rgb(40, 44, 52)", border_soft="rgb(44, 49, 58)",
    control="rgb(30, 33, 39)", control_hover="rgb(52, 57, 66)", border="rgb(70, 75, 86)",
    field="rgb(33, 37, 43)", bar="rgb(78, 84, 96)", rail="rgb(38, 38, 38)", rail_hover="rgb(48, 48, 48)",
    input="rgb(30, 34, 42)", input_border="rgb(34, 39, 48)", selected="rgb(60, 66, 78)")

LIGHT = Palette(
    name="Light", text="black", muted="rgb(95, 99, 104)", disabled="rgb(160, 164, 170)",
    window="rgb(253, 253, 253)", surface="rgb(240, 244, 252)", border_soft="rgb(244, 249, 255)",
    control="rgb(255, 255, 255)", control_hover="rgb(230, 234, 240)", border="rgb(214, 218, 224)",
    field="rgb(255, 255, 255)", bar="rgb(200, 205, 214)", rail="rgb(228, 228, 228)", rail_hover="rgb(248, 248, 248)",
    input="rgb(230, 234, 242)", input_border="rgb(234, 239, 248)", selected="rgb(210, 216, 228)")

PALETTES = {"dark": DARK, "light": LIGHT}


def palette_for(theme: str) -> Palette:
    return PALETTES.get((theme or "dark").lower(), DARK)


def accent_color(accent: str) -> str:
    """CSS colour of an accent name (or a #rrggbb value); unknown names fall back to red."""
    accent = (accent or "red").strip()
    if accent.startswith("#") or accent.startswith("rgb"):
        return accent
    return ACCENTS.get(accent.lower(), "#ff0000")


def qcolor(value: str) -> QColor:
    """QColor from a CSS colour: a name, #rrggbb or rgb(r, g, b)."""
    m = re.fullmatch(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", value.strip())
    if m:
        return QColor(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    color = QColor(value.strip())
    return color if color.isValid() else QColor("red")


MENU_QSS = """
QMenu {background-color: {surface}; border: 1px solid {border}; color: {text}; padding: 5px;}
QMenu::item {background-color: {surface}; color: {text}; padding: 4px 20px;}
QMenu::item:selected {color: {accent};}
QMenu::item:disabled {color: {disabled};}
QMenu::separator {height: 1px; background: {border}; margin: 4px 8px;}
"""


def menu_qss(theme: str, accent: str) -> str:
    """Stylesheet of a context menu (a QMenu is a top-level window), from the same palette as the app."""
    palette = palette_for(theme)
    tokens = {f: getattr(palette, f) for f in palette.__dataclass_fields__ if f != "name"}
    tokens["accent"] = accent_color(accent)
    return re.sub(r"\{(\w+)\}", lambda m: str(tokens.get(m.group(1), m.group(0))), MENU_QSS)


_template_cache = {}


def _template() -> str:
    if "t" not in _template_cache:
        _template_cache["t"] = (THEMES_DIR / "template.qss").read_text(encoding="utf-8")
    return _template_cache["t"]


def render_qss(theme: str, accent: str) -> str:
    """The application stylesheet for a theme and an accent, built in memory."""
    palette = palette_for(theme)
    tokens = {f: getattr(palette, f) for f in palette.__dataclass_fields__ if f != "name"}
    tokens["accent"] = accent_color(accent)
    # only {known_token}; other braces (none today) are left alone
    return re.sub(r"\{(\w+)\}", lambda m: str(tokens.get(m.group(1), m.group(0))), _template())


_svg_cache = {}


def tint_pixmap(svg_name: str, color, size: int) -> QPixmap:
    """Render icons/<svg_name>.svg at ``size`` px (device-pixel aware) and paint it in one colour."""
    path = ICONS_DIR / f"{svg_name}.svg"
    renderer = _svg_cache.get(path)
    if renderer is None:
        renderer = _svg_cache[path] = QSvgRenderer(str(path))
    scale = 2  # sharp on high-DPI screens
    image = QImage(size * scale, size * scale, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    view = renderer.viewBoxF()
    ratio = min(size * scale / view.width(), size * scale / view.height())
    w, h = view.width() * ratio, view.height() * ratio
    renderer.render(painter, QRectF((size * scale - w) / 2, (size * scale - h) / 2, w, h))
    painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
    painter.fillRect(image.rect(), QColor(color))
    painter.end()
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(scale)
    return pixmap


def tinted_icon(svg_name: str, color, size: int = 24) -> QIcon:
    return QIcon(tint_pixmap(svg_name, color, size))


class IconTheme(QObject):
    """Keeps the icon buttons tinted: text colour normally, accent while hovered."""

    # object name of the button -> (svg in dark theme, svg in light theme, size in px)
    ICONS = {
        "exit_button": ("exit", "exit", 14), "minimize_button": ("minimize", "minimize", 14),
        "maximize_button": ("maximize", "maximize", 14),
        "settings_button": ("settings2", "settings2", 28), "downloads_button": ("download", "download", 28),
        "back_button": ("back2", "back2", 28), "clear_cache": ("clear1", "clear1", 28),
        "reload_button": ("refresh", "refresh", 28), "dark_mode": ("dark_on", "light_on", 36),
    }

    def __init__(self, root: QObject):
        super().__init__(root)
        self.root = root
        self.palette = DARK
        self.accent = accent_color("red")
        self._buttons = {}

    def collect(self) -> None:
        """Find the icon buttons under the root widget (call after the widgets exist)."""
        from PySide6.QtWidgets import QPushButton
        for button in self.root.findChildren(QPushButton):
            name = button.objectName()
            if name in self.ICONS and name not in self._buttons:
                self._buttons[name] = button
                button.installEventFilter(self)

    def apply(self, theme: str, accent: str) -> None:
        self.palette = palette_for(theme)
        self.accent = accent_color(accent)
        self.collect()
        for name, button in self._buttons.items():
            self._set_icon(button, hover=False)

    def _set_icon(self, button, hover: bool) -> None:
        dark_svg, light_svg, size = self.ICONS[button.objectName()]
        svg = dark_svg if self.palette.is_dark else light_svg
        color = self.accent if hover else ("white" if self.palette.is_dark else "black")
        button.setIcon(tinted_icon(svg, color, size))
        button.setIconSize(button.iconSize().__class__(size, size))

    def eventFilter(self, obj, event):
        if obj.objectName() in self.ICONS:
            if event.type() == QEvent.Enter:
                self._set_icon(obj, hover=True)
            elif event.type() == QEvent.Leave:
                self._set_icon(obj, hover=False)
        return False
