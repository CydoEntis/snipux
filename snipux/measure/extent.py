"""How far what is under the pointer reaches."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QImage


def extent(image: QImage, at: QPoint, tolerance: int) -> QRect:
    """From `at` left, right, up and down, to the first pixel that is not its
    colour within `tolerance` a channel: how wide and how high the gap or the
    flat thing it is in is. In `image`'s pixels, and empty off it."""
    if not image.rect().contains(at):
        return QRect()
    x, y = at.x(), at.y()
    here = image.pixel(x, y)
    left = _reach(range(x, -1, -1), lambda each: image.pixel(each, y), here, tolerance)
    right = _reach(range(x, image.width()), lambda each: image.pixel(each, y), here, tolerance)
    top = _reach(range(y, -1, -1), lambda each: image.pixel(x, each), here, tolerance)
    bottom = _reach(range(y, image.height()), lambda each: image.pixel(x, each), here, tolerance)
    return QRect(QPoint(left, top), QPoint(right, bottom))


def _reach(along: range, colour_at, here: int, tolerance: int) -> int:
    last = along[0]
    for place in along:
        if not _alike(colour_at(place), here, tolerance):
            break
        last = place
    return last


def _alike(one: int, two: int, tolerance: int) -> bool:
    """Two colours as `QImage.pixel` gives them."""
    if one == two:
        return True
    return all(
        abs((one >> shift & 0xFF) - (two >> shift & 0xFF)) <= tolerance
        for shift in (0, 8, 16)
    )
