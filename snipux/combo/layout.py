"""Where each picture goes. In the pixels of the picture they make."""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QRectF, QSize, QSizeF

from .style import Between, Combo

# Of how wide the pictures are, stacked, or how high they are, side by side.
_GAP, _ARROW_GAP = 0.03, 0.09
_NAME = 0.07
# Between them there is at least this, and at the most that.
_LEAST, _MOST_GAP, _MOST_ARROW_GAP, _MOST_NAME = 12, 60, 160, 90
_LEAST_ARROW_GAP, _LEAST_NAME = 40, 28
# No more than this is asked for, however many and however big they are.
_MOST_PIXELS = 60_000_000


@dataclass(frozen=True)
class Layout:
    size: QSize
    pictures: list[QRectF]
    # What is above each of them, where they have names; the gaps otherwise.
    names: list[QRectF]
    gaps: list[QRectF]


def lay_out(sizes: list[QSize], combo: Combo) -> Layout:
    share = _level(sizes, combo.stacked)
    layout = _lay_out(share, combo)
    pixels = layout.size.width() * layout.size.height()
    if pixels > _MOST_PIXELS:
        by = math.sqrt(_MOST_PIXELS / pixels)
        layout = _lay_out([size * by for size in share], combo)
    return layout


def _level(sizes: list[QSize], stacked: bool) -> list[QSizeF]:
    """All as wide, or as high, as each other: as the smallest, but none less
    than half of what it was."""
    across = [size.width() if stacked else size.height() for size in sizes]
    level = max(min(across), max(across) / 2)
    return [QSizeF(size) * (level / each) for size, each in zip(sizes, across)]


def _lay_out(sizes: list[QSizeF], combo: Combo) -> Layout:
    level = sizes[0].width() if combo.stacked else sizes[0].height()
    named = combo.between is Between.NAMES
    name_h = _within(level * _NAME, _LEAST_NAME, _MOST_NAME) if named else 0
    gap = _gap(level, combo)
    pad = _within(level * _GAP, _LEAST, _MOST_GAP)
    pictures, names = [], []
    x = y = pad
    for size in sizes:
        names.append(QRectF(x, y, size.width(), name_h))
        pictures.append(QRectF(x, y + name_h, size.width(), size.height()))
        if combo.stacked:
            y += name_h + size.height() + gap
        else:
            x += size.width() + gap
    last = pictures[-1]
    whole = QSizeF(last.right() + pad, last.bottom() + pad)
    return Layout(whole.toSize(), pictures, names, _gaps(pictures, combo.stacked))


def _gap(level: float, combo: Combo) -> float:
    if combo.between is Between.ARROWS:
        return _within(level * _ARROW_GAP, _LEAST_ARROW_GAP, _MOST_ARROW_GAP)
    return _within(level * _GAP, _LEAST, _MOST_GAP)


def _gaps(pictures: list[QRectF], stacked: bool) -> list[QRectF]:
    gaps = []
    for one, two in zip(pictures, pictures[1:]):
        if stacked:
            gaps.append(QRectF(one.left(), one.bottom(), one.width(), two.top() - one.bottom()))
        else:
            gaps.append(QRectF(one.right(), one.top(), two.left() - one.right(), one.height()))
    return gaps


def _within(value: float, least: float, most: float) -> float:
    return round(max(least, min(value, most)))
