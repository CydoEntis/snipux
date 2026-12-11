"""A picture as rows of bytes, and what differs between two of them."""

from __future__ import annotations

from PySide6.QtCore import QRect
from PySide6.QtGui import QImage


def rows_of(image: QImage) -> list[bytes]:
    """Each row's pixels, without the padding Qt ends a row with."""
    width = image.width() * image.depth() // 8
    return [image.constScanLine(y)[:width].tobytes() for y in range(image.height())]


def changed_rect(before: list[bytes], after: list[bytes], pixel_bytes: int) -> QRect:
    """The smallest rectangle holding every pixel that differs. Empty when
    none does."""
    differing = [y for y, (old, new) in enumerate(zip(before, after)) if old != new]
    if not differing:
        return QRect()
    width = len(after[0]) // pixel_bytes
    left, right = width, 0
    for y in differing:
        left = _same_from_start(before[y], after[y], pixel_bytes, left)
        right = _same_to_end(before[y], after[y], pixel_bytes, right)
    return QRect(left, differing[0], right - left, differing[-1] - differing[0] + 1)


# By halving: comparing a slice is one memcmp.


def _same_from_start(old: bytes, new: bytes, pixel_bytes: int, most: int) -> int:
    """How many pixels at the start of the row are the same, up to `most`."""
    low, high = 0, most
    while low < high:
        middle = (low + high + 1) // 2
        cut = middle * pixel_bytes
        if old[:cut] == new[:cut]:
            low = middle
        else:
            high = middle - 1
    return low


def _same_to_end(old: bytes, new: bytes, pixel_bytes: int, least: int) -> int:
    """The pixel from which the rest of the row is the same, `least` or
    later."""
    low, high = least, len(new) // pixel_bytes
    while low < high:
        middle = (low + high) // 2
        cut = middle * pixel_bytes
        if old[cut:] == new[cut:]:
            high = middle
        else:
            low = middle + 1
    return low
