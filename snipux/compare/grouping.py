"""Changed cells that are near each other, as one group.

Each cell is grown by one cell all round first, so that two changes with up
to two unchanged cells between them -- about 16 pixels, the space between
words or between two lines of text -- touch and become one. Then touching
runs of cells are joined, row by row, the way connected parts of a picture
are labelled.
"""

from __future__ import annotations

import re

from PySide6.QtCore import QRect

_RUN = re.compile("1+")


def groups(cell_rows: list[int], columns: int) -> list[QRect]:
    """Where each group is, in cells."""
    grown = _grown(cell_rows, columns)
    joined = _Joined()
    above: list[tuple[int, int, int]] = []
    for y, row in enumerate(grown):
        here = [(start, end, joined.add(QRect(start, y, end - start, 1)))
                for start, end in _runs(row)]
        for one, other in _touching(above, here):
            joined.join(one, other)
        above = here
    return joined.extents()


def _grown(cell_rows: list[int], columns: int) -> list[int]:
    every = (1 << columns) - 1
    wide = [(row | row << 1 | row >> 1) & every for row in cell_rows]
    last = len(wide) - 1
    return [
        row | (wide[y - 1] if y > 0 else 0) | (wide[y + 1] if y < last else 0)
        for y, row in enumerate(wide)
    ]


def _runs(row: int) -> list[tuple[int, int]]:
    """Each run of set bits as (first, past the last), lowest bit first."""
    if not row:
        return []
    bits = bin(row)[:1:-1]
    return [(run.start(), run.end()) for run in _RUN.finditer(bits)]


def _touching(above, here):
    """The pairs of runs, one from each row, that meet at least at a corner.
    Both rows are in order, so one pass along each is enough."""
    i = j = 0
    while i < len(above) and j < len(here):
        top_start, top_end, top = above[i]
        start, end, run = here[j]
        if top_start <= end and start <= top_end:
            yield top, run
        if top_end < end:
            i += 1
        else:
            j += 1


class _Joined:
    """Union-find over the runs, each knowing the extent of its group."""

    def __init__(self):
        self._parent: list[int] = []
        self._extent: list[QRect] = []

    def add(self, extent: QRect) -> int:
        self._parent.append(len(self._parent))
        self._extent.append(extent)
        return len(self._parent) - 1

    def join(self, one: int, other: int) -> None:
        one, other = self._root(one), self._root(other)
        if one != other:
            self._parent[other] = one
            self._extent[one] = self._extent[one].united(self._extent[other])

    def extents(self) -> list[QRect]:
        return [
            extent for run, extent in enumerate(self._extent) if self._parent[run] == run
        ]

    def _root(self, run: int) -> int:
        while self._parent[run] != run:
            self._parent[run] = self._parent[self._parent[run]]
            run = self._parent[run]
        return run
