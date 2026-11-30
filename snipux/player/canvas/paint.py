"""What is painted over a recording, or in place of one."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, QSize
from PyQt6.QtGui import QColor, QPainter

from ... import design
from ...annotate.colours import rgba
from ...design import tokens

_M = tokens.PlayerMetric
_C = tokens.PlayerColor


def no_picture(painter: QPainter, rect: QRectF) -> None:
    painter.fillRect(rect, QColor("#101216"))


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
