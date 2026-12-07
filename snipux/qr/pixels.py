"""A picture as dark and light."""

from __future__ import annotations

import re
from typing import Iterator

from PySide6.QtGui import QImage

DARK, LIGHT = 1, 0
_RUN = re.compile(rb"\x00+|\x01+")


class Pixels:
    def __init__(self, grey: QImage, threshold: int, inverted: bool):
        """`inverted` is for a light code on a dark ground."""
        self.width, self.height = grey.width(), grey.height()
        step = grey.bytesPerLine()
        below, above = (LIGHT, DARK) if inverted else (DARK, LIGHT)
        table = bytes(below if level < threshold else above for level in range(256))
        raw = _bytes(grey).translate(table)
        self._rows = [
            raw[row * step : row * step + self.width] for row in range(self.height)
        ]
        self._columns: dict[int, bytes] = {}

    def is_dark(self, x: float, y: float) -> bool:
        column, row = int(x), int(y)
        return (
            0 <= row < self.height
            and 0 <= column < self.width
            and self._rows[row][column] == DARK
        )

    def row(self, y: int) -> bytes:
        return self._rows[y]

    def column(self, x: int) -> bytes:
        if x not in self._columns:
            self._columns[x] = bytes(row[x] for row in self._rows)
        return self._columns[x]


def runs(line: bytes) -> list[tuple[int, int, int]]:
    """Its (shade, start, length)s."""
    return [
        (line[match.start()], match.start(), match.end() - match.start())
        for match in _RUN.finditer(line)
    ]


def thresholds(grey: QImage) -> Iterator[tuple[int, bool]]:
    """Where to part dark from light, likeliest first, and which is the code."""
    middle = _between_the_shades(grey)
    for level in dict.fromkeys((middle, 128, 70, 190)):
        yield level, False
        yield level, True


def _between_the_shades(grey: QImage) -> int:
    """Otsu's: the level that leaves the two sides most unlike each other."""
    raw = _bytes(grey)
    counts = [raw.count(level) for level in range(256)]
    total, weighted = sum(counts), sum(level * n for level, n in enumerate(counts))
    best, best_spread, below, below_weighted = 128, -1.0, 0, 0
    for level, count in enumerate(counts):
        below += count
        below_weighted += level * count
        above = total - below
        if not below or not above:
            continue
        apart = below_weighted / below - (weighted - below_weighted) / above
        spread = below * above * apart * apart
        if spread > best_spread:
            best, best_spread = level + 1, spread
    return best


def _bytes(grey: QImage) -> bytes:
    bits = grey.constBits()
    bits = bits[:grey.sizeInBytes()]
    return bytes(bits)
