"""The changed pixels on a coarse grid: the first, quick look.

A cell is CELL × CELL pixels. A row of pixels is read as one big int, so that
or-ing rows together and asking which cells have anything in them are a few
shifts and ors done in C, never a Python loop over pixels. Each row of cells
comes out as an int too, a bit per cell.
"""

from __future__ import annotations

from .mask import Mask

CELL = 8
_RGB = 3
_PER_CELL = CELL * _RGB
_AS_DIGITS = bytes([ord("0")] + [ord("1")] * 255)


def changed_cells(mask: Mask) -> list[int]:
    """A bitmask a row of cells, bit n for the nth cell from the left."""
    blank = bytes(mask.width * _RGB)
    return [
        _cells_of(_rows_together(mask, top, blank), len(blank))
        for top in range(0, mask.height, CELL)
    ]


def columns(mask: Mask) -> int:
    return -(-mask.width // CELL)


def _rows_together(mask: Mask, top: int, blank: bytes) -> int:
    """The pixel rows of a row of cells or'd into one. Most of a screen has
    not changed, and a row equal to a blank one is a memcmp."""
    together = 0
    for y in range(top, min(top + CELL, mask.height)):
        row = mask.row(y)
        if row != blank:
            together |= int.from_bytes(row, "little")
    return together


def _cells_of(row: int, length: int) -> int:
    if not row:
        return 0
    starts = _or_of_each_cell(row).to_bytes(length, "little")[::_PER_CELL]
    return int(starts.translate(_AS_DIGITS)[::-1], 2)


def _or_of_each_cell(row: int) -> int:
    """Each byte made the or of itself and the bytes after it, a cell's
    worth: then the first byte of a cell says whether any of it changed.
    Spans that double each time, put together the way the binary digits of
    a cell's width add up to it."""
    spans = [row]
    while 1 << len(spans) <= _PER_CELL:
        widest = spans[-1]
        spans.append(widest | widest >> (8 << (len(spans) - 1)))
    together, done = 0, 0
    for power in reversed(range(len(spans))):
        if _PER_CELL & (1 << power):
            together |= spans[power] >> (8 * done)
            done += 1 << power
    return together
