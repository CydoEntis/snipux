"""Where the top bar goes: along the top of its monitor, unless the
selection or its rail is there."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize

# Between the monitor's edge and the bar.
MARGIN = 16
# The size chips above a selection, which are part of what to keep clear.
_CHIPS_H = 30


def top_left(screen: QRectF, size: QSize, selection: QRectF, rail: QRectF) -> QPoint:
    """The bar's top-left, all in the host window's coordinates. `selection`
    and `rail` are empty where there is none.

    The top, or else the bottom, clear of both. With neither free the bar
    goes over the picture, never over the rail.
    """
    x = round(screen.center().x() - size.width() / 2)
    top = QPoint(x, round(screen.y() + MARGIN))
    bottom = QPoint(x, round(screen.bottom() - MARGIN - size.height()))
    if not selection.isEmpty():
        selection = selection.adjusted(0, -_CHIPS_H, 0, 0)
    for taken in ((selection, rail), (rail,)):
        for position in (top, bottom):
            area = QRectF(position.x(), position.y(), size.width(), size.height())
            if not any(area.intersects(rect) for rect in taken):
                return position
    return top
