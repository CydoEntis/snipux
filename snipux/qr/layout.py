"""Which modules of a code are data, in the order they were written."""

from __future__ import annotations

from typing import Iterator

# The column of the line of alternating modules, which is stepped over.
_TIMING = 6


def data_places(size: int, version: int) -> Iterator[tuple[int, int]]:
    """Up and down, two columns at a time, from the right."""
    taken = _not_data(size, version)
    upward = True
    for right in [*range(size - 1, _TIMING, -2), 5, 3, 1]:
        for row in range(size - 1, -1, -1) if upward else range(size):
            for column in (right, right - 1):
                if not taken[row][column]:
                    yield row, column
        upward = not upward


def _not_data(size: int, version: int) -> list[list[bool]]:
    taken = [[False] * size for _row in range(size)]

    def take(rows: range, columns: range) -> None:
        for row in rows:
            for column in columns:
                taken[row][column] = True

    take(range(9), range(9))
    take(range(9), range(size - 8, size))
    take(range(size - 8, size), range(9))
    take(range(_TIMING, _TIMING + 1), range(size))
    take(range(size), range(_TIMING, _TIMING + 1))
    if version >= 7:
        take(range(6), range(size - 11, size - 8))
        take(range(size - 11, size - 8), range(6))
    for row, column in _alignment(size, version):
        take(range(row - 2, row + 3), range(column - 2, column + 3))
    return taken


def _alignment(size: int, version: int) -> list[tuple[int, int]]:
    """The middles of the small squares, which are everywhere on a lattice but
    in the three corners."""
    if version == 1:
        return []
    count = version // 7 + 2
    step = 26 if version == 32 else (version * 4 + count * 2 + 1) // (count * 2 - 2) * 2
    lines = [_TIMING] + [size - 7 - step * back for back in range(count - 2, -1, -1)]
    first, last = lines[0], lines[-1]
    corners = ((first, first), (first, last), (last, first))
    return [
        (row, column) for row in lines for column in lines if (row, column) not in corners
    ]
