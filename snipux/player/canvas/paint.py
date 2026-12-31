"""What is painted over a recording, or in place of one."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, QSizeF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen

from ... import design
from ...annotate.colours import rgba
from ...design import tokens

_M = tokens.PlayerMetric
_C = tokens.PlayerColor


def no_picture(painter: QPainter, rect: QRectF) -> None:
    painter.fillRect(rect, QColor("#101216"))


def fitted(painter: QPainter, room: QRectF, picture: QImage) -> None:
    size = QSizeF(picture.size()).scaled(room.size(), Qt.AspectRatioMode.KeepAspectRatio)
    place = QRectF(QPointF(), size)
    place.moveCenter(room.center())
    painter.drawImage(place, picture)


def close_ups(painter: QPainter, rects: list[QRectF]) -> None:
    """What is on screen here once it plays."""
    pen = QPen(QColor(tokens.Color.ACCENT))
    pen.setWidthF(1.5)
    pen.setStyle(Qt.PenStyle.DashLine)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for rect in rects:
        painter.drawRect(rect)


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
