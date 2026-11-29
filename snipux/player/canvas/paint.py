"""What is painted around the picture and over it."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath

from ... import design, markedit
from ...design import tokens
from ..colours import rgba

_M = tokens.PlayerMetric
_C = tokens.PlayerColor


def frame_under(painter: QPainter, rect: QRectF) -> None:
    """Shadow, then ring, then picture -- the ring only reads as a halo when
    it sits under the 1px stroke, the same order the image editor uses."""
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(0, 0, 0, 90))
    painter.drawRoundedRect(rect.adjusted(-2, 6, 2, 14), 10, 10)
    painter.setBrush(rgba("#ffffff", 0.02))
    ring = _M.FRAME_RING
    painter.drawRoundedRect(rect.adjusted(-ring, -ring, ring, ring), 5, 5)


def no_picture(painter: QPainter, rect: QRectF) -> None:
    painter.fillRect(rect, QColor("#101216"))


def frame_over(painter: QPainter, rect: QRectF) -> None:
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QColor(tokens.Win.IMAGE_BORDER))
    painter.drawRect(rect)


def crop(painter: QPainter, whole: QRectF, kept: QRectF) -> None:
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


def paused(painter: QPainter, rect: QRectF) -> None:
    painter.fillRect(rect, rgba(_C.PAUSE_SCRIM, 0.28))
    diameter = _M.PLAY_OVERLAY_D
    badge = QRectF(0, 0, diameter, diameter)
    badge.moveCenter(rect.center())
    painter.setBrush(rgba(_C.PAUSE_BADGE_BG, 0.82))
    painter.setPen(rgba(_C.PAUSE_BADGE_EDGE, 0.16))
    painter.drawEllipse(badge)
    glyph = design.icon("play", QColor(_C.PAUSE_BADGE_FG)).pixmap(QSize(30, 30))
    painter.drawPixmap(
        QPointF(badge.center().x() - 13, badge.center().y() - 15), glyph
    )
