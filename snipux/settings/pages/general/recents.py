"""The ways to show recents, each with a small drawing of itself."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen

from ....i18n import tr
from ... import kit
from ...kit import palette

_LINE = "#4A5059"
_SHOT = "#2C3138"
_SHOT_EDGE = "#3D434C"
_STRIP = "#1C2025"
_STRIP_EDGE = "#2B2F36"
_STRIP_W = 74
# (left, top, width, height, degrees) of what hangs on the line, drawn for a
# picture `_LINE_W` wide.
_HUNG = (
    (16, 26, 54, 40, -4), (82, 24, 54, 46, 3), (148, 22, 54, 38, -2), (214, 20, 54, 44, 4),
)
_LINE_W = 284
_HOT = 2
_GRID_GAP, _GRID_H = 9, 31


def recents_cards(chosen: str) -> kit.PictureCards:
    return kit.PictureCards(
        [
            ("clothesline", tr("Clothesline"),
             tr("Hung on a line across the monitor you're on."), draw_clothesline),
            ("stack", tr("Stack"),
             tr("A full-height strip down the side your tray is on."), draw_stack),
            ("grid", tr("Grid"),
             tr("Everything at once, by day, with filters."), draw_grid),
        ],
        chosen,
        tr("Show recents as"),
    )


def draw_clothesline(painter: QPainter, rect: QRectF) -> None:
    # Squeezed to fit a narrow card rather than losing the last picture.
    painter.scale(min(1.0, rect.width() / _LINE_W), 1.0)
    painter.setPen(QPen(QColor(_LINE), 2))
    painter.drawLine(-10, 31, int(max(rect.width(), _LINE_W)) + 10, 23)
    for index, (left, top, width, height, degrees) in enumerate(_HUNG):
        painter.save()
        painter.translate(left + width / 2, top + height / 2)
        painter.rotate(degrees)
        _shot(painter, QRectF(-width / 2, -height / 2, width, height), index == _HOT)
        painter.restore()


def draw_stack(painter: QPainter, rect: QRectF) -> None:
    strip = QRectF(rect.right() - _STRIP_W, rect.top(), _STRIP_W, rect.height())
    painter.fillRect(strip, QColor(_STRIP))
    painter.fillRect(QRectF(strip.left(), strip.top(), 1, strip.height()), QColor(_STRIP_EDGE))
    for index in range(3):
        _shot(painter, QRectF(strip.left() + 9, 9 + index * 29, _STRIP_W - 18, 22), index == 0)


def draw_grid(painter: QPainter, rect: QRectF) -> None:
    wide = (rect.width() - 4 * _GRID_GAP) / 3
    for index in range(6):
        row, column = divmod(index, 3)
        left = rect.left() + _GRID_GAP + column * (wide + _GRID_GAP)
        top = rect.top() + 16 + row * (_GRID_H + _GRID_GAP)
        _shot(painter, QRectF(left, top, wide, _GRID_H), index == 0)


def _shot(painter: QPainter, box: QRectF, hot: bool) -> None:
    if hot:
        fill = QColor(palette.accent())
        fill.setAlphaF(0.85)
        painter.setPen(Qt.PenStyle.NoPen)
    else:
        fill = QColor(_SHOT)
        painter.setPen(QPen(QColor(_SHOT_EDGE), 1))
    painter.setBrush(fill)
    painter.drawRoundedRect(box, 3, 3)
