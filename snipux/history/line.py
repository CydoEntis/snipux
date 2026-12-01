"""The clothesline: a rope with everything pegged to it."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QWidget

from ..design import tokens
from ..winchrome import ui_font
from .entries import Entry
from .hungcard import HungCard
from .metrics import (
    EDGE,
    EMPTY,
    GAP,
    HINT,
    PEG_H,
    PICTURE_FRACTION,
    PICTURE_MAX_H,
    PICTURE_MIN_H,
    SCRIM_ALPHA,
)
from .rail import Rail
from .rope import Rope
from .sway import Sway

_NOTE_H = 40
# Degrees. Much more and a wide card's corners swing out of its widget.
_PUT_UP, _PULLED = 1.8, 1.3


class Line(Rail):
    """Cards along a rope, which stays put while they are pulled along it."""

    SCRIM_ALPHA = SCRIM_ALPHA

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self._sway = Sway(self)
        self._sway.swung.connect(self._swing)

    def _make_card(self, entry: Entry, place: int) -> HungCard:
        tall = round(self.height() * PICTURE_FRACTION)
        return HungCard(entry, place, min(PICTURE_MAX_H, max(PICTURE_MIN_H, tall)), self)

    # -- along the rope ----------------------------------------------------

    def _length(self) -> int:
        return sum(card.width() + GAP for card in self.cards) - GAP

    def _arrange(self) -> None:
        rope = Rope(self.size())
        x = max(EDGE, (self.width() - self._length()) // 2) - self._offset
        for card in self.cards:
            # The rope runs through the top third of the peg.
            rope_y = rope.y_at(x + card.pegged_at)
            card.move(x, round(rope_y - PEG_H / 3))
            x += card.width() + GAP
        self.update()

    def _furthest(self) -> int:
        return max(0, self._length() + 2 * EDGE - self.width())

    def _out_of_view(self, card: HungCard) -> int:
        left, right = card.x() - EDGE, card.x() + card.width() + EDGE
        return min(left, 0) or max(right - self.width(), 0)

    def _on_pulled(self, by: int) -> None:
        self._sway.start(-_PULLED if by > 0 else _PULLED)

    def _swing(self, degrees: float) -> None:
        for card in self.cards:
            card.set_swing(degrees)

    # -- events ------------------------------------------------------------

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sway.start(_PUT_UP)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._sway.stop()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rope = Rope(self.size())
        rope.paint(painter)
        painter.setPen(QColor(tokens.Win.TEXT_SECONDARY))
        painter.setFont(ui_font(13.0, 500))
        middle = Qt.AlignmentFlag.AlignCenter
        if not self.cards:
            below = round(rope.lowest) + _NOTE_H
            painter.drawText(0, below, self.width(), _NOTE_H, middle, EMPTY)
        painter.drawText(0, self.height() - 2 * _NOTE_H, self.width(), _NOTE_H, middle, HINT)
        painter.end()
