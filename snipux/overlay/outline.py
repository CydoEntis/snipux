"""A freeform selection's outline, carried along when its bounds change."""

from __future__ import annotations

from PySide6.QtCore import QRect
from PySide6.QtGui import QPainterPath, QTransform


def follow(outline: QPainterPath | None, old: QRect, new: QRect) -> QPainterPath | None:
    """`outline` stretched from the `old` bounds onto the `new` ones, so a
    freeform shape stays the shape the user drew when its frame is dragged.
    None when there is no outline, or nothing to stretch it from."""
    if outline is None or old.width() <= 0 or old.height() <= 0:
        return None
    sx = new.width() / old.width()
    sy = new.height() / old.height()
    transform = QTransform(
        sx, 0, 0, sy, new.left() - old.left() * sx, new.top() - old.top() * sy,
    )
    return transform.map(outline)
