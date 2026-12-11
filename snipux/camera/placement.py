"""Where the bubble goes before the user moves it."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF

# Logical pixels in from the recorded area's edges.
MARGIN = 16


def bubble_top_left(recorded: QRectF, diameter: int) -> QPoint:
    """The bottom-left corner of `recorded`, inside it, so the bubble is in
    the video. Both in logical virtual-desktop coordinates.

    Bottom-left because that is where people expect it, and where it is
    least often on top of what a recording is of: text starts top-left, and
    a window's own controls sit top-right. A region too small to hold it
    with a margin gets it against its own corner instead."""
    left = recorded.left() + MARGIN
    if left + diameter > recorded.right():
        left = recorded.left()
    top = recorded.bottom() - MARGIN - diameter
    if top < recorded.top():
        top = recorded.top()
    return QPoint(round(left), round(top))
