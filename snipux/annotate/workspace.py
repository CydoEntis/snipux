"""What a document lies on in the editor windows."""

from __future__ import annotations

from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QPainter, QRadialGradient

from ..design import tokens


def paint_workspace(painter: QPainter, rect: QRect) -> None:
    """A radial, centred high and left of centre per the token."""
    _kind, (cx, cy), radius, stops = tokens.Gradient.WORKSPACE
    gradient = QRadialGradient(
        rect.width() * cx, rect.height() * cy, rect.width() * radius
    )
    for position, colour in stops:
        gradient.setColorAt(position, QColor(colour))
    painter.fillRect(rect, gradient)
