"""Holding a crop to a shape. Every rectangle here is in the document's own
pixels."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF


def largest_within(box: QRectF, aspect: float) -> QRectF:
    """The largest box of `aspect` (width over height) in the middle of
    `box`."""
    width = min(box.width(), box.height() * aspect)
    fitted = QRectF(0, 0, width, width / aspect)
    fitted.moveCenter(box.center())
    return fitted


def held_to(
    box: QRectF,
    aspect: float,
    grip: str,
    pressed: QPointF | None,
    before: QRectF,
    whole: QRectF,
) -> QRectF:
    """`box`, as a drag by `grip` made it, brought to `aspect`. The side or
    corner across from the one dragged stays where it was, or where a new
    box was `pressed`."""
    if grip == "new":
        anchor = pressed
        right = box.center().x() >= anchor.x()
        down = box.center().y() >= anchor.y()
    else:
        right, down = "w" not in grip, "n" not in grip
        anchor = QPointF(
            before.left() if right else before.right(),
            before.top() if down else before.bottom(),
        )
    # A side dragged alone says its own length; a corner, the width.
    width = box.height() * aspect if grip in ("n", "s") else box.width()
    across = whole.right() - anchor.x() if right else anchor.x() - whole.left()
    along = whole.bottom() - anchor.y() if down else anchor.y() - whole.top()
    width = min(width, across, along * aspect)
    height = width / aspect
    return QRectF(
        anchor.x() if right else anchor.x() - width,
        anchor.y() if down else anchor.y() - height,
        width, height,
    )
