"""Where a rail goes for a selection."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize

from . import style


def rail_position(selection: QRectF, bounds: QRectF, size: QSize) -> tuple[QPoint, str]:
    """The top-left of a rail of `size`, and where that is: "below" the
    selection, "above" it where there is no room below, or "inside" its bottom
    edge where there is room for neither.

    `bounds` is the usable area of the selection's monitor, never the whole
    window: a staggered desk has gaps no monitor shows. Same coordinates in
    and out.
    """
    gap, margin = style.Metric.RAIL_GAP, style.Metric.EDGE_MARGIN
    side = "below"
    top = selection.bottom() + gap
    if top + size.height() > bounds.bottom() - margin:
        side = "above"
        top = selection.top() - gap - size.height()
        if top < bounds.top() + margin:
            side = "inside"
            top = min(selection.bottom(), bounds.bottom()) - size.height() - gap
            top = max(top, bounds.top() + margin)
    left = selection.center().x() - size.width() / 2
    left = max(bounds.left() + margin, min(left, bounds.right() - margin - size.width()))
    return QPoint(round(left), round(top)), side


def menu_side(rail_side: str) -> str:
    """Which way a rail's menus open: away from the screen's edge."""
    return "down" if rail_side == "above" else "up"


def tip_side(rail_side: str) -> str:
    """Below the button, wherever the rail is; one with no room flips."""
    return "below"
