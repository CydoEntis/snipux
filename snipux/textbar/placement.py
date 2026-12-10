"""Where the text bar goes: above its label, or below it near the top."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize

from snipux.rail import style

_GAP = 8


def text_bar_position(label: QRectF, bounds: QRectF, size: QSize) -> tuple[QPoint, str]:
    """The bar's top-left and the side of `label` it is on, "above" or
    "below". All window-local logical."""
    margin = style.Metric.EDGE_MARGIN
    top, side = label.top() - _GAP - size.height(), "above"
    if top < bounds.top() + margin:
        top, side = label.bottom() + _GAP, "below"
    right = bounds.right() - margin - size.width()
    left = max(bounds.left() + margin, min(label.left(), right))
    return QPoint(round(left), round(top)), side
