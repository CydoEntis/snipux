"""Painting the live screen's marks onto one monitor's window."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect
from PySide6.QtGui import QColor, QPainter

from snipux.shapes import Shape

from .ink import LiveInk

# Not quite nothing. Windows hands a click on a fully clear pixel of a
# translucent window to whatever is under it, so a window of nothing would
# draw nothing; one 255th of black is still invisible.
_CATCHES_CLICKS = QColor(0, 0, 0, 1)


def paint_live(
    painter: QPainter,
    area: QRect,
    ink: LiveInk,
    drawing: Shape | None,
    monitor_origin: QPointF,
) -> None:
    """`area` is the window's own rect. Marks are in virtual-desktop logical
    pixels, and `monitor_origin` is where this window's top-left is in them:
    taking it away puts a mark where it was drawn, on whichever monitor that
    was, and leaves the rest to be clipped off."""
    painter.fillRect(area, _CATCHES_CLICKS)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(-monitor_origin)
    for mark, strength in ink.shown():
        painter.setOpacity(strength)
        mark.draw(painter)
    painter.setOpacity(1.0)
    if drawing is not None:
        drawing.draw(painter)
