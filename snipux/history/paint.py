"""The shapes the recents are drawn from."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen

_SHADOW_STEPS = 5


def faded(colour: str, alpha: float) -> QColor:
    shade = QColor(colour)
    shade.setAlphaF(alpha)
    return shade


def css(colour: str, alpha: float = 1.0) -> str:
    shade = QColor(colour)
    return f"rgba({shade.red()}, {shade.green()}, {shade.blue()}, {round(alpha * 255)})"


def rounded(painter: QPainter, rect: QRectF, radius: float, fill: QColor | str) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(fill))
    painter.drawRoundedRect(rect, radius, radius)


def ring(
    painter: QPainter, rect: QRectF, radius: float, colour: QColor | str, width: float = 1.0
) -> None:
    """Just outside `rect`."""
    half = width / 2
    painter.setPen(QPen(QColor(colour), width))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(
        rect.adjusted(-half, -half, half, half), radius + half, radius + half
    )


def shadow(painter: QPainter, rect: QRectF, radius: float, spread: float, drop: float) -> None:
    """A soft one under `rect`: a few faint shapes, each a little larger.
    Far cheaper than a blur, and these are repainted as the line swings."""
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(faded("#000000", 0.09))
    for step in range(1, _SHADOW_STEPS + 1):
        grown = spread * step / _SHADOW_STEPS
        painter.drawRoundedRect(
            rect.adjusted(-grown, -grown + drop, grown, grown + drop),
            radius + grown, radius + grown,
        )


def panel(painter: QPainter, rect: QRectF, radius: float, fill: QColor | str) -> None:
    """A floating bar: its fill and a faint edge."""
    rounded(painter, rect, radius, fill)
    ring(painter, rect.adjusted(1, 1, -1, -1), radius - 1, faded("#ffffff", 0.07))
