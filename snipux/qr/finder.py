"""Finding the three squares in a code's corners.

A line across the middle of one, either way, is dark, light, dark, light and
dark in the proportions 1 : 1 : 3 : 1 : 1.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import combinations
from typing import Iterator

from .pixels import DARK, Pixels, runs

_PROPORTIONS = (1, 1, 3, 1, 1)
# How far from them a run may be, in modules.
_SLACK = 0.6
_LEAST_MODULE = 1.0
# Beyond this many squares the picture is something else, and every three of
# them would be tried.
_MOST_SQUARES = 24


@dataclass(frozen=True)
class Square:
    """The middle of one, in pixels, and how many of them its module is."""

    x: float
    y: float
    module: float

    def is_by(self, other: Square) -> bool:
        return math.hypot(self.x - other.x, self.y - other.y) < 3 * self.module


@dataclass(frozen=True)
class Corners:
    top_left: Square
    top_right: Square
    bottom_left: Square

    @property
    def size(self) -> int:
        """How many modules the code is across, if it is one."""
        module = (self.top_left.module + self.top_right.module + self.bottom_left.module) / 3
        sides = _apart(self.top_left, self.top_right) + _apart(self.top_left, self.bottom_left)
        across = sides / 2 / module + 7
        return 4 * round((across - 17) / 4) + 17


def find_corners(pixels: Pixels) -> Iterator[Corners]:
    squares = _squares(pixels)[:_MOST_SQUARES]
    for three in combinations(squares, 3):
        corners = _arranged(three)
        if corners is not None:
            yield corners


def _arranged(three: tuple[Square, Square, Square]) -> Corners | None:
    """As the corners of a code, where they could be: two sides as long as
    each other, at a right angle."""
    modules = [square.module for square in three]
    if max(modules) > 1.5 * min(modules):
        return None
    # The one opposite the longest side.
    corner = max(three, key=lambda at: _apart(*[other for other in three if other is not at]))
    one, two = (other for other in three if other is not corner)
    ax, ay, bx, by = one.x - corner.x, one.y - corner.y, two.x - corner.x, two.y - corner.y
    side, other_side = math.hypot(ax, ay), math.hypot(bx, by)
    if abs(side - other_side) > 0.1 * max(side, other_side):
        return None
    if abs(ax * bx + ay * by) > 0.1 * side * other_side:
        return None
    # Clockwise from the top right to the bottom left, as y goes down.
    if ax * by - ay * bx < 0:
        one, two = two, one
    return Corners(corner, one, two)


def _apart(one: Square, two: Square) -> float:
    return math.hypot(one.x - two.x, one.y - two.y)


def _squares(pixels: Pixels) -> list[Square]:
    """The surest first: the most lines go through the middle of it."""
    seen: list[list[Square]] = []
    for y in range(pixels.height):
        for x, module in _crossings(pixels.row(y)):
            square = _confirmed(pixels, x, y, module)
            if square is not None:
                _add(seen, square)
    seen.sort(key=len, reverse=True)
    return [_mean(group) for group in seen]


def _add(seen: list[list[Square]], square: Square) -> None:
    for group in seen:
        if group[0].is_by(square):
            group.append(square)
            return
    seen.append([square])


def _confirmed(pixels: Pixels, x: float, y: int, module: float) -> Square | None:
    """The square whose middle is about there, seen from the other way too."""
    for middle, high in _crossings(pixels.column(int(x))):
        if abs(middle - y) <= 2 * module and 0.6 < high / module < 1.7:
            return Square(x, middle, (module + high) / 2)
    return None


def _mean(group: list[Square]) -> Square:
    count = len(group)
    return Square(
        sum(each.x for each in group) / count,
        sum(each.y for each in group) / count,
        sum(each.module for each in group) / count,
    )


def _crossings(line: bytes) -> Iterator[tuple[float, float]]:
    """(middle, module) of each place `line` crosses a square."""
    found = runs(line)
    for first in range(len(found) - 4):
        if found[first][0] != DARK:
            continue
        lengths = [length for _shade, _start, length in found[first : first + 5]]
        module = sum(lengths) / 7
        if module >= _LEAST_MODULE and _is_a_square(lengths, module):
            _shade, start, length = found[first + 2]
            yield start + length / 2, module


def _is_a_square(lengths: list[int], module: float) -> bool:
    return all(
        abs(length - share * module) <= _SLACK * module * max(1, share / 2)
        for length, share in zip(lengths, _PROPORTIONS)
    )
