"""The modules of a code."""

from __future__ import annotations

from .finder import Corners
from .message import Unreadable
from .pixels import Pixels

Modules = list[list[bool]]

# How far the middle of a corner's square is from the edges of the code.
_IN = 3.5
_LEAST_SIZE, _MOST_SIZE = 21, 177


def read_modules(pixels: Pixels, corners: Corners) -> Modules:
    """[row][column], whichever way up the code is."""
    size = corners.size
    if not _LEAST_SIZE <= size <= _MOST_SIZE:
        raise Unreadable
    start, across, down = corners.top_left, corners.top_right, corners.bottom_left
    span = size - 2 * _IN
    right = ((across.x - start.x) / span, (across.y - start.y) / span)
    below = ((down.x - start.x) / span, (down.y - start.y) / span)
    modules = []
    for row in range(size):
        v = row + 0.5 - _IN
        x, y = start.x + v * below[0], start.y + v * below[1]
        modules.append([
            pixels.is_dark(x + u * right[0], y + u * right[1])
            for u in (column + 0.5 - _IN for column in range(size))
        ])
    return modules
