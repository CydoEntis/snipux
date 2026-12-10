"""The picture comparing makes: the newer one with a box round every change,
or both side by side with the same boxes on each, under a line saying how
many there are. In the pixels of the picture made."""

from __future__ import annotations

from enum import Enum

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QImage, QPainter, QPen

from snipux.i18n import tr
from snipux.winchrome import ui_font

from .finding import Differences

_GROUND = "#f3f4f6"
_INK = "#1d1f24"
# Not the accent: a box has to stand out from whatever was snipped, and a
# loud magenta-red is the colour a screen is least made of.
_BOX = "#ff1f5a"
_HALO = "#ffffff"
_LEFT_OUT = "#8a8f99"


class Way(Enum):
    # Shown as they are, so in the language in use.
    MARKED = tr("Changes")
    SIDE_BY_SIDE = tr("Side by side")


WAYS = tuple(Way)


def picture_of_changes(
    older: QImage, newer: QImage, differences: Differences, way: Way
) -> QImage:
    older, newer = _in_pixels(older), _in_pixels(newer)
    said = differences.said()
    if way is Way.SIDE_BY_SIDE:
        shown, names = [older, newer], [tr("Before"), tr("After  ·  {said}", said=said)]
    else:
        shown, names = [newer], [said]
    level = max(picture.height() for picture in shown)
    pad, header = _within(level * 0.02, 8, 40), _within(level * 0.05, 28, 84)
    made = QImage(_size(shown, pad, header), QImage.Format.Format_RGB32)
    made.fill(QColor(_GROUND))
    painter = QPainter(made)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setFont(ui_font(header * 0.5, 600))
    x = pad
    for picture, name in zip(shown, names):
        _paint_name(painter, QRect(x, pad, picture.width(), header), name)
        at = QPoint(x, pad + header)
        painter.drawImage(at, picture)
        _paint_boxes(painter, at, differences, level)
        x += picture.width() + pad
    painter.end()
    return made


def _in_pixels(image: QImage) -> QImage:
    """A picture of a scaled screen is otherwise drawn at its logical size."""
    image = QImage(image)
    image.setDevicePixelRatio(1.0)
    return image


def _size(shown: list[QImage], pad: int, header: int) -> QSize:
    wide = sum(picture.width() for picture in shown) + pad * (len(shown) + 1)
    high = max(picture.height() for picture in shown) + header + pad * 2
    return QSize(wide, high)


def _paint_name(painter: QPainter, room: QRect, name: str) -> None:
    shown = QFontMetrics(painter.font()).elidedText(
        name, Qt.TextElideMode.ElideRight, room.width()
    )
    painter.setPen(QColor(_INK))
    painter.drawText(room, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, shown)


def _paint_boxes(painter: QPainter, at: QPoint, differences: Differences, level: int) -> None:
    """Drawn just outside each box, so its line covers nothing that changed."""
    width = _within(level / 360, 2, 8)
    if differences.sizes_differ:
        compared = QRect(at, differences.compared)
        _paint_frame(painter, compared, QPen(QColor(_LEFT_OUT), width / 2, Qt.PenStyle.DashLine))
    for box in differences.boxes:
        outline = QRectF(box.translated(at)).adjusted(-width / 2, -width / 2, width / 2, width / 2)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(_HALO), width + 2))
        painter.drawRect(outline)
        painter.setPen(QPen(QColor(_BOX), width))
        painter.drawRect(outline)


def _paint_frame(painter: QPainter, area: QRect, pen: QPen) -> None:
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(pen)
    painter.drawRect(QRectF(area))


def _within(value: float, least: int, most: int) -> int:
    return round(max(least, min(value, most)))
