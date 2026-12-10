"""What is painted around a picture on the workspace, and over it."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath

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
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QColor(tokens.Color.ACCENT))
    painter.drawRect(kept)
    painter.setPen(QColor(tokens.Color.ACCENT_FG))
    painter.setBrush(QColor(tokens.Color.ACCENT))
    half = _M.CROP_HANDLE / 2
    for point in markedit.box_handles(kept).values():
        painter.drawEllipse(point, half, half)
