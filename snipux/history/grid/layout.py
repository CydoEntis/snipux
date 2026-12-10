"""Where the grid's headings and cards go: as many columns as fit, a heading
wherever the day changes."""

from __future__ import annotations

from typing import NamedTuple

from PySide6.QtCore import QPoint

from ..card import card_height
from ..describing import section_of
from ..entries import Entry, taken_at
from ..metrics import CHIP_H, CHIPS_TOP, GRID_BOTTOM, GRID_GAP, GRID_HEADING_H, GRID_MIN_W, GRID_SIDE


class Placed(NamedTuple):
    """In the grid's content, which scrolls: logical pixels."""

    columns: int
    card_width: int
    cards: list[QPoint]                     # each card's top left
    headings: list[tuple[int, str]]         # top, and what it says
    height: int


def columns_for(width: int) -> int:
    return max(1, (width - 2 * GRID_SIDE + GRID_GAP) // (GRID_MIN_W + GRID_GAP))


def place(entries: list[Entry], width: int) -> Placed:
    """`entries` newest first, so that each day's are together."""
    columns = columns_for(width)
    room = width - 2 * GRID_SIDE
    wide = max(1, (room - (columns - 1) * GRID_GAP) // columns)
    tall = card_height(wide)
    cards, headings = [], []
    y, column, section = CHIPS_TOP + CHIP_H, 0, None
    for entry in entries:
        heading = section_of(taken_at(entry))
        if heading != section:
            y += (tall if section is not None else 0)
            headings.append((y, heading))
            y, column, section = y + GRID_HEADING_H, 0, heading
        elif column == columns:
            y, column = y + tall + GRID_GAP, 0
        cards.append(QPoint(GRID_SIDE + column * (wide + GRID_GAP), y))
        column += 1
    height = y + (tall if cards else 0) + GRID_BOTTOM
    return Placed(columns, wide, cards, headings, height)
