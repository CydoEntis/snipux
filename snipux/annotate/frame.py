"""What is painted around a picture on the workspace, and over it."""

from __future__ import annotations

from PySide6.QtCore import QLineF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

from .. import markedit
from ..design import tokens
from .colours import rgba

_M = tokens.PlayerMetric
_C = tokens.PlayerColor


def paint_under(painter: QPainter, rect: QRectF) -> None:
    """Shadow, then ring, then picture -- the ring only reads as a halo when
    it sits under the 1px stroke."""
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(0, 0, 0, 90))
    painter.drawRoundedRect(rect.adjusted(-2, 6, 2, 14), 10, 10)
    painter.setBrush(rgba("#ffffff", 0.02))
    ring = _M.FRAME_RING
    painter.drawRoundedRect(rect.adjusted(-ring, -ring, ring, ring), 5, 5)


def paint_over(painter: QPainter, rect: QRectF) -> None:
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QColor(tokens.Win.IMAGE_BORDER))
    painter.drawRect(rect)


def paint_crop(painter: QPainter, whole: QRectF, kept: QRectF) -> None:
    outside = QPainterPath()
    outside.addRect(whole)
    hole = QPainterPath()
    hole.addRect(kept)
    painter.fillPath(outside.subtracted(hole), rgba(_C.CROP_SCRIM, 0.62))
    _paint_thirds(painter, kept)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor("#f4f4f5"), 1))
    painter.drawRect(kept)
    _paint_grips(painter, kept)


def _paint_thirds(painter: QPainter, kept: QRectF) -> None:
    painter.setPen(QPen(QColor(255, 255, 255, 80), 1))
    for part in (1 / 3, 2 / 3):
        x = kept.left() + kept.width() * part
        y = kept.top() + kept.height() * part
        painter.drawLine(QLineF(x, kept.top(), x, kept.bottom()))
        painter.drawLine(QLineF(kept.left(), y, kept.right(), y))


def _paint_grips(painter: QPainter, kept: QRectF) -> None:
    """Squares on the corners, bars along the middles of the sides."""
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#f4f4f5"))
    side = _M.CROP_HANDLE + 3
    for name, point in markedit.box_handles(kept).items():
        wide, high = side, side
        if len(name) == 1:
            wide, high = (2 * side, 6) if name in "ns" else (6, 2 * side)
        grip = QRectF(0, 0, wide, high)
        grip.moveCenter(point)
        painter.drawRoundedRect(grip, 2.5, 2.5)
