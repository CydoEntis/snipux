"""Where a bar's menu opens, as a function of rectangles."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QSize

from snipux.design import tokens


def menu_top_left(size: QSize, anchor, *, above: bool, within) -> QPoint:
    """The top-left that puts a menu of `size` on the wanted side of `anchor`,
    flipped to the other side when it would not fit, and kept inside `within`
    whatever happens -- or left where it falls when that is None.

    Both the flip and the clamp are why this exists. The delay menu opened
    downward unconditionally, so with the recording bar low on the screen its
    rows ran off the bottom edge and under the taskbar, where "5s" could not
    be clicked at all. And nothing ever looked at the left and right edges, so
    a menu anchored to a control near a screen edge ran off sideways for the
    same reason.

    Every rect here is in the same coordinates.
    """
    offset = tokens.FlowMetric.MENU_OFFSET
    top_if_above = anchor.top() - offset - size.height()
    top_if_below = anchor.bottom() + offset
    y = top_if_above if above else top_if_below
    x = anchor.center().x() - size.width() / 2
    if within is not None:
        fits_above = top_if_above >= within.top()
        fits_below = top_if_below + size.height() <= within.bottom()
        if above and not fits_above and fits_below:
            y = top_if_below
        elif not above and not fits_below and fits_above:
            y = top_if_above
        # Clamped last, and to the left edge if the menu is somehow wider
        # than the screen: a menu whose left edge is off-screen has lost its
        # first column of text, which is the one carrying the labels.
        x = max(min(x, within.right() - size.width()), within.left())
        y = max(min(y, within.bottom() - size.height()), within.top())
    return QPoint(round(x), round(y))
