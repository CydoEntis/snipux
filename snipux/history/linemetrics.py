"""How big the line's cards are on a screen of a given size, and where they
go."""

from __future__ import annotations

from typing import NamedTuple

from PySide6.QtCore import QSize

from .metrics import (
    CARD_PAD, DESIGN_W, FOOTER_H, LINE_CARD_MAX_W, LINE_CARD_MIN_W, LINE_CARD_W, LINE_LEAD,
    LINE_ROOM, LINE_STEP, LINE_TOP, LINE_TOP_SHARE, THUMB_RATIO,
)


class LineMetrics(NamedTuple):
    """Logical pixels."""

    card: int       # a card's width
    step: int       # from one card to the next
    lead: int       # the first card's left, with the line at its start
    top: int        # where the rope's ends are

    def in_view(self, width: int) -> int:
        """How many whole cards fit."""
        return max(1, (width - self.lead) // self.step)


def metrics_for(size: QSize) -> LineMetrics:
    """A third of the screen's width, unless that would not fit its height."""
    wide = size.width() * LINE_CARD_W / DESIGN_W
    tallest = size.height() * LINE_ROOM - FOOTER_H - CARD_PAD
    card = min(wide, tallest * THUMB_RATIO + 2 * CARD_PAD, LINE_CARD_MAX_W)
    card = round(max(card, LINE_CARD_MIN_W))
    scale = card / LINE_CARD_W
    return LineMetrics(
        card=card,
        step=card + round((LINE_STEP - LINE_CARD_W) * scale),
        lead=round(LINE_LEAD * scale),
        top=min(LINE_TOP, round(size.height() * LINE_TOP_SHARE)),
    )
