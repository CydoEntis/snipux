"""Byte grids held in one big integer each, so that the interpreter's own C
loops do the per-cell work.

A grid is `columns` cells wide and some rows high, one byte a cell, row 0
first. As an integer it is little-endian, so the first cell is the lowest byte
and dropping the top `n` rows is a right shift by `n` rows. Values are halved
to seven bits before they are subtracted: with the eighth bit set on one side
no lane can borrow from its neighbour, so one subtraction compares every cell
at once. A whole grid of 250,000 cells is compared in about a millisecond.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache

HALVE = bytes(value >> 1 for value in range(256))
# What a difference lane holds for two equal cells.
EQUAL = 128


@lru_cache(maxsize=64)
def filled(value: int, count: int) -> int:
    """A grid of `count` cells that all hold `value`."""
    return int.from_bytes(bytes([value]) * count, "little")


def from_bytes(cells: bytes) -> int:
    return int.from_bytes(cells, "little")


def to_bytes(grid: int, count: int) -> bytes:
    return grid.to_bytes(count, "little")


def difference(left: int, right: int, count: int) -> int:
    """`left - right` a cell, centred on `EQUAL`; never 0 in any lane."""
    return (left | filled(0x80, count)) - right


def where(test: Callable[[int], bool]) -> bytes:
    """A `bytes.translate` table: 0xFF for each difference lane whose signed
    difference passes `test`."""
    return bytes(0xFF if test(lane - EQUAL) else 0 for lane in range(256))


_DIGITS = bytes(0x31 if lane else 0x30 for lane in range(256))


def packed(mask: int, count: int) -> tuple[int, bytes]:
    """A 0xFF/0 mask as one bit a cell, the first cell lowest, and the ASCII
    digits it was packed from, the first cell first."""
    digits = to_bytes(mask, count).translate(_DIGITS)
    return (int(digits[::-1], 2) if digits else 0), digits


def rows_between(first: int, end: int, columns: int) -> int:
    """A 0xFF/0 mask of the rows `first` up to `end`."""
    above = filled(0xFF, first * columns)
    return filled(0xFF, max(end, first) * columns) & ~above


def row_counts(mask: int, count: int, columns: int) -> list[int]:
    """How many cells of each row a 0xFF/0 mask covers."""
    cells = to_bytes(mask, count)
    return [
        cells.count(b"\xff", start, start + columns)
        for start in range(0, count, columns)
    ]


def shifted(grid: int, amount: int) -> int:
    """`grid >> amount`, where a negative amount shifts the other way."""
    return grid >> amount if amount >= 0 else grid << -amount
