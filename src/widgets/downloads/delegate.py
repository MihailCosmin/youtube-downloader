"""Painting of the queue rows (docs/ui-redesign.md, 'Target layout').

A row has a status icon and the title (elided at the right), then the status line. The
running item gets a progress bar with the exact percent and stage, and a third line with
'30.1 / 48.2 MB · 3.4 MB/s · 0:05 left'. Buttons at the right of the title line (hovered,
selected or running rows) trigger the row actions of rows.py; a click on them emits
action_clicked and never changes the selection.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPolygonF, QPixmap
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QToolTip

from downloads.progress import CANCELLED, DONE, DOWNLOADING, FAILED, PAUSED, PROCESSING
from downloads.queue import ITEM_ROLE
from themes.theme import accent_color, palette_for, qcolor
from widgets.downloads.rows import (CANCEL, MOVE_UP, OPEN_FOLDER, PAUSE, REMOVE, RESUME, RETRY,
                                    action_label, bar_percent, hover_actions, is_running, row_text)

PAD_X = 8
PAD_Y = 6
GAP = 3
ICON = 12
BUTTON = 22
BUTTON_GAP = 2
BAR_HEIGHT = 6
THUMB_W = 64
THUMB_H = 36  # 16:9, the mqdefault.jpg ratio


def _color(name: str, fallback: str = "red") -> QColor:
    color = QColor((name or "").lower())
    return color if color.isValid() else QColor(fallback)


def _alpha(color: QColor, alpha: int) -> QColor:
    result = QColor(color)
    result.setAlpha(alpha)
    return result


@dataclass
class RowColors:
    text: QColor
    muted: QColor
    accent: QColor
    hover: QColor
    button_hover: QColor
    selected: QColor
    track: QColor
    separator: QColor
    done: QColor
    failed: QColor
    paused: QColor

    @classmethod
    def for_theme(cls, dark: bool, accent: str) -> "RowColors":
        acc = qcolor(accent_color(accent))
        pal = palette_for("dark" if dark else "light")
        text = qcolor(pal.text)
        ink = 255 if dark else 0
        if dark:
            status = (QColor("#3fb950"), QColor("#f85149"), QColor("#d29922"))
        else:
            status = (QColor("#1a7f37"), QColor("#cf222e"), QColor("#9a6700"))
        return cls(text, qcolor(pal.muted), acc, QColor(ink, ink, ink, 14 if dark else 12),
                   QColor(ink, ink, ink, 36 if dark else 30), _alpha(acc, 70 if dark else 55),
                   qcolor(pal.border), qcolor(pal.control_hover), *status)


def small_font(font: QFont) -> QFont:
    small = QFont(font)
    if font.pointSizeF() > 0:
        small.setPointSizeF(max(7.0, font.pointSizeF() * 0.9))
    elif font.pixelSize() > 0:
        small.setPixelSize(max(9, round(font.pixelSize() * 0.9)))
    return small


class QueueDelegate(QStyledItemDelegate):
    action_clicked = Signal(str, str)  # (action, item id)

    def __init__(self, view, colors: RowColors | None = None, thumbs=None):
        super().__init__(view)
        self.view = view
        self.thumbs = thumbs  # ThumbnailCache or None (no thumbnails)
        self.colors = colors or RowColors.for_theme(True, "red")
        self.phase = 0.0  # 0-1, position of the moving segment of indeterminate bars
        self._pressed: tuple[str, str] | None = None  # (item id, action) under a pressed mouse button

    # -- geometry ----------------------------------------------------------------------
    @staticmethod
    def _title_height(option) -> int:
        return max(option.fontMetrics.height(), BUTTON)

    @staticmethod
    def _line_height(option) -> int:
        return QFontMetrics(small_font(option.font)).height()

    def sizeHint(self, option, index):
        item = index.data(ITEM_ROLE)
        lines = 2 if item is not None and is_running(item) else 1
        height = PAD_Y * 2 + self._title_height(option) + lines * (GAP + self._line_height(option))
        if self.thumbs is not None:
            height = max(height, PAD_Y * 2 + THUMB_H)
        return QSize(max(option.rect.width(), 200), height)

    def _hovered(self, option) -> bool:
        pos = getattr(self.view, "hover_pos", None)
        return pos is not None and option.rect.contains(pos)

    def _shows_buttons(self, option, item) -> bool:
        return self._hovered(option) or bool(option.state & QStyle.State_Selected) or is_running(item)

    def button_rects(self, option, item) -> list[tuple[str, QRect]]:
        """Hover buttons of a row, left to right, in viewport coordinates."""
        actions = hover_actions(item)
        rect = option.rect
        top = rect.top() + PAD_Y + (self._title_height(option) - BUTTON) // 2
        x = rect.right() - PAD_X - len(actions) * BUTTON - (len(actions) - 1) * BUTTON_GAP + 1
        result = []
        for action in actions:
            result.append((action, QRect(x, top, BUTTON, BUTTON)))
            x += BUTTON + BUTTON_GAP
        return result

    def action_at(self, option, item, pos) -> str | None:
        for action, rect in self.button_rects(option, item):
            if rect.contains(pos):
                return action
        return None

    # -- painting ----------------------------------------------------------------------
    def paint(self, painter: QPainter, option, index):
        item = index.data(ITEM_ROLE)
        if item is None:
            return super().paint(painter, option, index)
        colors = self.colors
        rect = option.rect
        texts = row_text(item)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)

        if option.state & QStyle.State_Selected:
            painter.fillRect(rect, colors.selected)
        elif self._hovered(option):
            painter.fillRect(rect, colors.hover)
        painter.setPen(QPen(colors.separator, 1))
        painter.drawLine(QPointF(rect.left() + PAD_X, rect.bottom() + 0.5), QPointF(rect.right() - PAD_X + 1, rect.bottom() + 0.5))  # one crisp pixel row

        title_h = self._title_height(option)
        line_h = self._line_height(option)
        top = rect.top() + PAD_Y
        left = rect.left() + PAD_X
        right = rect.right() - PAD_X
        if self.thumbs is not None:
            thumb = QRectF(left, rect.top() + (rect.height() - THUMB_H) / 2, THUMB_W, THUMB_H)
            draw_thumbnail(painter, thumb, self.thumbs.pixmap(item), colors)
            left += THUMB_W + 8
        text_left = left + ICON + 8

        draw_status_icon(painter, item.status, QRectF(left, top + (title_h - ICON) / 2, ICON, ICON), colors)

        buttons = self.button_rects(option, item) if self._shows_buttons(option, item) else []
        title_right = buttons[0][1].left() - 6 if buttons else right
        font = QFont(option.font)
        painter.setFont(font)
        painter.setPen(colors.text)
        fm = QFontMetrics(font)
        painter.drawText(QRect(text_left, top, max(0, title_right - text_left), title_h),
                         Qt.AlignVCenter | Qt.AlignLeft, fm.elidedText(texts.title, Qt.ElideRight, max(0, title_right - text_left)))

        small = small_font(option.font)
        sfm = QFontMetrics(small)
        painter.setFont(small)
        line2 = top + title_h + GAP
        width = max(0, right - text_left)
        if is_running(item):
            status_w = min(sfm.horizontalAdvance(texts.status) + 2, int(width * 0.55))
            bar = QRectF(text_left, line2 + (line_h - BAR_HEIGHT) / 2, max(0, width - status_w - 8), BAR_HEIGHT)
            draw_bar(painter, bar, bar_percent(item), self.phase, colors)
            painter.setPen(colors.text)
            painter.drawText(QRect(right - status_w, line2, status_w, line_h), Qt.AlignVCenter | Qt.AlignRight,
                             sfm.elidedText(texts.status, Qt.ElideRight, status_w))
            painter.setPen(colors.muted)
            painter.drawText(QRect(text_left, line2 + line_h + GAP, width, line_h), Qt.AlignVCenter | Qt.AlignLeft,
                             sfm.elidedText(texts.detail, Qt.ElideRight, width))
        else:
            painter.setPen(status_color(item.status, colors))
            painter.drawText(QRect(text_left, line2, width, line_h), Qt.AlignVCenter | Qt.AlignLeft,
                             sfm.elidedText(texts.status, Qt.ElideRight, width))

        hover_pos = getattr(self.view, "hover_pos", None)
        for action, button in buttons:
            hot = hover_pos is not None and button.contains(hover_pos)
            if hot:
                painter.setPen(Qt.NoPen)
                painter.setBrush(colors.button_hover)
                painter.drawRoundedRect(QRectF(button), 4, 4)
            inner = QRectF(button).adjusted(5, 5, -5, -5)
            draw_action_icon(painter, action, inner, colors.accent if hot else colors.text)
        painter.restore()

    # -- events ------------------------------------------------------------------------
    def editorEvent(self, event, model, option, index):
        item = index.data(ITEM_ROLE)
        kind = event.type()
        if item is None or kind not in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick):
            return super().editorEvent(event, model, option, index)
        if event.button() != Qt.LeftButton:
            return super().editorEvent(event, model, option, index)
        action = self.action_at(option, item, event.position().toPoint())
        if action is None:
            if kind == QEvent.MouseButtonRelease:
                self._pressed = None
            return super().editorEvent(event, model, option, index)
        if kind == QEvent.MouseButtonPress:
            self._pressed = (item.id, action)
        elif kind == QEvent.MouseButtonRelease:
            if self._pressed == (item.id, action):
                self.action_clicked.emit(action, item.id)
            self._pressed = None
        return True

    def helpEvent(self, event, view, option, index):
        item = index.data(ITEM_ROLE) if index.isValid() else None
        if item is None or event.type() != QEvent.ToolTip:
            return super().helpEvent(event, view, option, index)
        action = self.action_at(option, item, event.pos())
        text = action_label(action, item) if action else row_text(item).tooltip
        QToolTip.showText(event.globalPos(), text, view)
        return True


def draw_thumbnail(painter: QPainter, rect: QRectF, pixmap: QPixmap | None, colors: RowColors) -> None:
    """The thumbnail scaled to fill a rounded rect (cropped, not stretched); a placeholder
    with a play triangle while it is loading or missing."""
    painter.save()
    clip = QPainterPath()
    clip.addRoundedRect(rect, 4, 4)
    painter.setClipPath(clip)
    if pixmap is None or pixmap.isNull():
        painter.fillRect(rect, colors.track)
        painter.setPen(Qt.NoPen)
        painter.setBrush(_alpha(colors.muted, 140))
        c = rect.center()
        painter.drawPolygon(QPolygonF([QPointF(c.x() - 5, c.y() - 7), QPointF(c.x() + 7, c.y()),
                                       QPointF(c.x() - 5, c.y() + 7)]))
    else:
        scaled = pixmap.scaled(rect.size().toSize(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        painter.drawPixmap(QPointF(rect.left() + (rect.width() - scaled.width()) / 2,
                                   rect.top() + (rect.height() - scaled.height()) / 2), scaled)
    painter.restore()


def status_color(status: str, colors: RowColors) -> QColor:
    return {DONE: colors.done, FAILED: colors.failed, PAUSED: colors.paused}.get(status, colors.muted)


def draw_bar(painter: QPainter, rect: QRectF, percent: float | None, phase: float, colors: RowColors) -> None:
    """Rounded progress bar; percent None draws a segment moving with phase (0-1)."""
    if rect.width() <= 0:
        return
    radius = rect.height() / 2
    painter.setPen(Qt.NoPen)
    painter.setBrush(colors.track)
    painter.drawRoundedRect(rect, radius, radius)
    painter.setBrush(colors.accent)
    if percent is None:
        segment = rect.width() * 0.3
        x = rect.left() - segment + (rect.width() + segment) * (phase % 1.0)
        fill = QRectF(max(rect.left(), x), rect.top(), 0, rect.height())
        fill.setRight(min(rect.right(), x + segment))
    else:
        fill = QRectF(rect.left(), rect.top(), rect.width() * percent / 100.0, rect.height())
    if fill.width() > 0:
        painter.save()
        clip = QPainterPath()
        clip.addRoundedRect(rect, radius, radius)
        painter.setClipPath(clip)
        painter.drawRect(fill)
        painter.restore()


def _pen(color: QColor, width: float = 1.6) -> QPen:
    pen = QPen(color, width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    return pen


def draw_status_icon(painter: QPainter, status: str, r: QRectF, colors: RowColors) -> None:
    painter.save()
    painter.setBrush(Qt.NoBrush)
    if status == DONE:
        painter.setPen(_pen(colors.done, 2.0))
        painter.drawPolyline(QPolygonF([QPointF(r.left() + r.width() * 0.1, r.center().y()),
                                        QPointF(r.left() + r.width() * 0.4, r.bottom() - r.height() * 0.15),
                                        QPointF(r.right() - r.width() * 0.05, r.top() + r.height() * 0.15)]))
    elif status == FAILED:
        painter.setPen(Qt.NoPen)
        painter.setBrush(colors.failed)
        painter.drawEllipse(r)
        painter.setPen(_pen(QColor("white"), 1.8))
        cx = r.center().x()
        painter.drawLine(QPointF(cx, r.top() + r.height() * 0.25), QPointF(cx, r.center().y() + r.height() * 0.08))
        painter.drawPoint(QPointF(cx, r.bottom() - r.height() * 0.22))
    elif status == PAUSED:
        painter.setPen(Qt.NoPen)
        painter.setBrush(colors.paused)
        w = r.width() * 0.3
        painter.drawRect(QRectF(r.left() + r.width() * 0.12, r.top() + 1, w, r.height() - 2))
        painter.drawRect(QRectF(r.right() - r.width() * 0.12 - w, r.top() + 1, w, r.height() - 2))
    elif status == CANCELLED:
        painter.setPen(_pen(colors.muted, 1.5))
        painter.drawEllipse(r.adjusted(1, 1, -1, -1))
        painter.drawLine(QPointF(r.left() + 3, r.bottom() - 3), QPointF(r.right() - 3, r.top() + 3))
    elif status == DOWNLOADING:
        painter.setPen(_pen(colors.accent, 2.0))
        cx = r.center().x()
        painter.drawLine(QPointF(cx, r.top() + 1), QPointF(cx, r.bottom() - 2))
        painter.drawPolyline(QPolygonF([QPointF(r.left() + 2, r.center().y() + 1), QPointF(cx, r.bottom() - 1),
                                        QPointF(r.right() - 2, r.center().y() + 1)]))
    elif status == PROCESSING:
        painter.setPen(_pen(colors.accent, 2.0))
        painter.drawArc(r.adjusted(1, 1, -1, -1), 90 * 16, -270 * 16)
    else:  # waiting
        painter.setPen(_pen(colors.muted, 1.5))
        painter.drawEllipse(r.adjusted(1, 1, -1, -1))
    painter.restore()


def draw_action_icon(painter: QPainter, action: str, r: QRectF, color: QColor) -> None:
    painter.save()
    painter.setBrush(Qt.NoBrush)
    painter.setPen(_pen(color))
    if action == PAUSE:
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        w = r.width() * 0.3
        painter.drawRect(QRectF(r.left() + r.width() * 0.1, r.top(), w, r.height()))
        painter.drawRect(QRectF(r.right() - r.width() * 0.1 - w, r.top(), w, r.height()))
    elif action in (CANCEL, REMOVE):
        painter.drawLine(r.topLeft() + QPointF(1, 1), r.bottomRight() - QPointF(1, 1))
        painter.drawLine(r.topRight() + QPointF(-1, 1), r.bottomLeft() + QPointF(1, -1))
    elif action == RESUME:
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawPolygon(QPolygonF([QPointF(r.left() + 1, r.top()), QPointF(r.right(), r.center().y()),
                                       QPointF(r.left() + 1, r.bottom())]))
    elif action == RETRY:
        painter.drawArc(r, 60 * 16, 290 * 16)
        # arrow head at the start of the arc (60 degrees)
        angle = math.radians(60)
        tip = QPointF(r.center().x() + r.width() / 2 * math.cos(angle), r.center().y() - r.height() / 2 * math.sin(angle))
        painter.drawPolyline(QPolygonF([tip + QPointF(-4, -1), tip, tip + QPointF(-1, 4)]))
    elif action == MOVE_UP:
        painter.drawPolyline(QPolygonF([QPointF(r.left(), r.center().y() + 2), QPointF(r.center().x(), r.top() + 1),
                                        QPointF(r.right(), r.center().y() + 2)]))
        painter.drawLine(QPointF(r.center().x(), r.top() + 1), QPointF(r.center().x(), r.bottom()))
    elif action == OPEN_FOLDER:
        path = QPainterPath()
        path.moveTo(r.left(), r.bottom())
        path.lineTo(r.left(), r.top() + 1)
        path.lineTo(r.left() + r.width() * 0.4, r.top() + 1)
        path.lineTo(r.left() + r.width() * 0.5, r.top() + r.height() * 0.2)
        path.lineTo(r.right(), r.top() + r.height() * 0.2)
        path.lineTo(r.right(), r.bottom())
        path.closeSubpath()
        painter.drawPath(path)
    else:
        painter.drawEllipse(r)
    painter.restore()
