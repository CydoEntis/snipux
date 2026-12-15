"""Snipux's own editor, small: the image editor with its Backdrop button,
and the video editor's timeline. Drawn in the window colours of the theme
in use, around a snip of the make-believe screen."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
)

from snipux import design
from snipux.design import tokens
from snipux.i18n import tr
from snipux.winchrome import ui_font
from snipux.winchrome.titlebar import title_bar_mark_pixmap

from ..desk import SELECTION, paint_desktop

FRAME = QRectF(64, 14, 512, 262)
_TITLE_H = 26
_FOOTER_H = 42
_RAIL_W = 40
_TOOLS = ("crop", "pen", "arrow", "text", "blur")
BUTTON_H = 26


def frame(painter: QPainter, rect: QRectF = FRAME, *, footer: bool = True) -> None:
    """A Snipux window: its body, title bar and, if `footer`, footer."""
    win = tokens.Win
    outline = QPainterPath()
    outline.addRoundedRect(rect, 9, 9)
    painter.fillPath(outline, QColor(win.WINDOW_BG))
    painter.save()
    painter.setClipPath(outline)
    painter.fillRect(QRectF(rect.left(), rect.top(), rect.width(), _TITLE_H), QColor(win.CHROME_BG))
    if footer:
        painter.fillRect(footer_of(rect), QColor(win.CHROME_BG))
    painter.restore()
    painter.setPen(QPen(QColor(win.SEPARATOR), 1))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(rect, 9, 9)
    mark = title_bar_mark_pixmap(12)
    if not mark.isNull():
        painter.drawPixmap(QRectF(rect.left() + 10, rect.top() + 7, 12, 12).toRect(), mark)


def measured(draw: Callable[[QPainter], QRectF]) -> QRectF:
    """Where `draw` puts something, found by drawing it once off screen."""
    scratch = QImage(8, 8, QImage.Format.Format_ARGB32)
    painter = QPainter(scratch)
    place = draw(painter)
    painter.end()
    return place


def footer_of(rect: QRectF = FRAME) -> QRectF:
    return QRectF(rect.left(), rect.bottom() - _FOOTER_H, rect.width(), _FOOTER_H)


def snip(painter: QPainter, into: QRectF, radius: float = 0.0) -> None:
    """The snip of the make-believe screen, fitted into `into`."""
    painter.save()
    clip = QPainterPath()
    clip.addRoundedRect(into, radius, radius)
    painter.setClipPath(clip)
    painter.translate(into.topLeft())
    painter.scale(into.width() / SELECTION.width(), into.height() / SELECTION.height())
    painter.translate(-SELECTION.topLeft())
    paint_desktop(painter)
    painter.restore()


def fitted(room: QRectF) -> QRectF:
    """The biggest box of the snip's shape that fits in `room`, centred."""
    scale = min(room.width() / SELECTION.width(), room.height() / SELECTION.height())
    box = QRectF(0, 0, SELECTION.width() * scale, SELECTION.height() * scale)
    box.moveCenter(room.center())
    return box


def button(painter: QPainter, text: str, right: float, *, accent: bool = False,
           icon: str = "") -> QRectF:
    """A footer button ending at `right`; where it went."""
    win = tokens.Win
    font = ui_font(9.5, 600)
    width = QFontMetricsF(font).horizontalAdvance(text) + (34 if icon else 22)
    rect = QRectF(right - width, footer_of().center().y() - BUTTON_H / 2, width, BUTTON_H)
    painter.setPen(Qt.PenStyle.NoPen if accent else QPen(QColor(win.CONTROL_BORDER), 1))
    painter.setBrush(QColor(tokens.Color.ACCENT if accent else win.CONTROL_BG))
    painter.drawRoundedRect(rect, 6, 6)
    words = rect.adjusted(24 if icon else 0, 0, 0, 0)
    if icon:
        glyph = QRectF(rect.left() + 9, rect.center().y() - 6.5, 13, 13)
        design.paint_icon(painter, icon, win.TEXT_PRIMARY, glyph)
    painter.setFont(font)
    painter.setPen(QColor("#111318" if accent else win.TEXT_PRIMARY))
    painter.drawText(words, Qt.AlignmentFlag.AlignCenter if not icon else
                     Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
    return rect


def editor(painter: QPainter, k: float, backdrop: float = 0.0) -> QRectF:
    """The image editor, faded in by `k`, its picture on a backdrop as far
    as `backdrop` has got. Where its Backdrop button is."""
    painter.save()
    painter.setOpacity(painter.opacity() * min(1.0, k))
    frame(painter)
    _tool_rail(painter)
    canvas = QRectF(FRAME.left() + _RAIL_W + 10, FRAME.top() + _TITLE_H + 10,
                    FRAME.width() - _RAIL_W - 20, FRAME.height() - _TITLE_H - _FOOTER_H - 20)
    _backdrop(painter, canvas, backdrop)
    save = button(painter, tr("Save"), FRAME.right() - 10, accent=True)
    copy = button(painter, tr("Copy"), save.left() - 8)
    place = button(painter, tr("Backdrop"), copy.left() - 8, icon="image")
    painter.restore()
    return place


def _tool_rail(painter: QPainter) -> None:
    for index, name in enumerate(_TOOLS):
        glyph = QRectF(FRAME.left() + 12, FRAME.top() + _TITLE_H + 14 + index * 30, 16, 16)
        design.paint_icon(painter, name, tokens.Win.ICON_IDLE, glyph)


def _backdrop(painter: QPainter, canvas: QRectF, k: float) -> None:
    picture = fitted(canvas)
    if k > 0:
        ground = QLinearGradient(canvas.topLeft(), canvas.bottomRight())
        ground.setColorAt(0.0, QColor(tokens.Color.ACCENT))
        ground.setColorAt(1.0, QColor("#6d5ce7"))
        painter.save()
        painter.setOpacity(painter.opacity() * k)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ground)
        painter.drawRoundedRect(picture, 6, 6)
        painter.restore()
        inset = picture.width() * 0.09 * k
        picture = picture.adjusted(inset, inset * 0.7, -inset, -inset * 0.7)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, round(70 * k)))
        painter.drawRoundedRect(picture.translated(0, 4), 8, 8)
    snip(painter, picture, 8 * k)


def pin_card(painter: QPainter, place: QRectF, source: QPointF) -> None:
    """The part of the screen at `source` held on top at `place`, as a pin."""
    for spread in range(8, 0, -2):
        shade = QPainterPath()
        shade.addRoundedRect(place.adjusted(-spread, -spread + 4, spread, spread + 4), 8, 8)
        painter.fillPath(shade, QColor(0, 0, 0, 22))
    painter.save()
    clip = QPainterPath()
    clip.addRoundedRect(place, 6, 6)
    painter.setClipPath(clip)
    painter.translate(place.topLeft() - source)
    paint_desktop(painter)
    painter.restore()
    painter.setPen(QPen(QColor(tokens.Color.ACCENT), 1.5))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(place, 6, 6)
