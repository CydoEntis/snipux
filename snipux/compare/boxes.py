"""From groups of cells to the boxes drawn: exact, without noise, padded, and
none over another."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect

from .cells import CELL
from .mask import Mask

# A change no more than this across, and no longer than that, is taken for
# noise: a blinking text caret (a pixel or two wide, a line high), or a pixel
# or two of an edge smoothed differently. Anything wider or longer is kept.
# A full stop typed is no bigger, but typing it moves the caret beside it,
# and the two are one change.
NOISE_ACROSS, NOISE_LONG = 3, 48
# Room between a change and its box, so the box does not hide its edge.
PADDING = 4
_RGB = 3


def boxes(mask: Mask, cell_groups: list[QRect]) -> list[QRect]:
    """In image pixels, top to bottom."""
    whole = QRect(0, 0, mask.width, mask.height)
    exact = (_changed_within(mask, _in_pixels(group).intersected(whole))
             for group in cell_groups)
    kept = [box for box in exact if box is not None and not is_noise(box)]
    padded = [box.adjusted(-PADDING, -PADDING, PADDING, PADDING).intersected(whole)
              for box in kept]
    return sorted(_apart(padded), key=lambda box: (box.top(), box.left()))


def is_noise(box: QRect) -> bool:
    across, long = sorted((box.width(), box.height()))
    return across <= NOISE_ACROSS and long <= NOISE_LONG


def _in_pixels(cells: QRect) -> QRect:
    return QRect(cells.x() * CELL, cells.y() * CELL, cells.width() * CELL, cells.height() * CELL)


def _changed_within(mask: Mask, area: QRect) -> QRect | None:
    """The smallest rectangle around every changed pixel in `area`."""
    found = None
    for y in range(area.top(), area.bottom() + 1):
        row = mask.row(y, area.left(), area.right() + 1)
        rest = row.lstrip(b"\0")
        if not rest:
            continue
        left = area.left() + (len(row) - len(rest)) // _RGB
        right = area.left() + (len(row.rstrip(b"\0")) - 1) // _RGB
        line = QRect(QPoint(left, y), QPoint(right, y))
        found = line if found is None else found.united(line)
    return found


def _apart(boxes: list[QRect]) -> list[QRect]:
    """Any two that overlap made into one, until none do."""
    boxes = list(boxes)
    joined = True
    while joined:
        joined = False
        for i, box in enumerate(boxes):
            other = next((other for other in boxes[i + 1:] if box.intersects(other)), None)
            if other is not None:
                boxes.remove(other)
                boxes[i] = box.united(other)
                joined = True
                break
    return boxes
