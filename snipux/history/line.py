"""The clothesline: a rope with everything pegged to it."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QWheelEvent
from PyQt6.QtWidgets import QWidget

from ..design import tokens
from ..winchrome import ui_font
from .entries import Entry
from .hungcard import HungCard
from .metrics import EDGE, GAP, PEG_H, PICTURE_FRACTION, PICTURE_MAX_H, PICTURE_MIN_H
from .rope import Rope
from .sway import Sway

_EMPTY = "Nothing on the line yet. What you copy or save with Snipux hangs here."
_HINT = "Click to look    Ctrl+C copy    Del delete    Esc close"
_NOTE_H = 40
# Degrees. Much more and a wide card's corners swing out of its widget.
_PUT_UP, _PULLED = 1.8, 1.3


class Line(QWidget):
    """Cards along a rope, which stays put while they are pulled along it."""

    opened = pyqtSignal(object)             # an Entry
    acted = pyqtSignal(object, object)      # an Action, an Entry

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.cards: list[HungCard] = []
        self._offset = 0
        self._sway = Sway(self)
        self._sway.swung.connect(self._swing)

    # -- what is on it -----------------------------------------------------

    def hang(self, entries: list[Entry]) -> None:
        kept = self.current()
        place = 0 if kept is None else [card.entry for card in self.cards].index(kept)
        for card in self.cards:
            card.hide()
            # Not now: one of them may be what asked for this.
            card.deleteLater()
        self.cards = [self._card(entry, n) for n, entry in enumerate(entries)]
        self._arrange()
        if kept is not None and self.cards:
            self._hold(entries.index(kept) if kept in entries else place)

    def _card(self, entry: Entry, place: int) -> HungCard:
        tall = round(self.height() * PICTURE_FRACTION)
        card = HungCard(entry, place, min(PICTURE_MAX_H, max(PICTURE_MIN_H, tall)), self)
        card.opened.connect(self._on_opened)
        card.acted.connect(self._on_acted)
        card.show()
        return card

    # `sender()`, because a lambda holding this line, kept by a card on it, is
    # a cycle Python cannot see into.

    def _on_opened(self) -> None:
        self.opened.emit(self.sender().entry)

    def _on_acted(self, action) -> None:
        self.acted.emit(action, self.sender().entry)

    # -- which one has the keyboard ----------------------------------------

    def current(self) -> Entry | None:
        for card in self.cards:
            if card.hasFocus():
                return card.entry
        return None

    def hold(self, entry: Entry) -> None:
        for place, card in enumerate(self.cards):
            if card.entry == entry:
                self._hold(place)

    def step(self, by: int) -> None:
        if not self.cards:
            return
        held = [n for n, card in enumerate(self.cards) if card.hasFocus()]
        self._hold(held[0] + by if held else 0)

    def _hold(self, place: int) -> None:
        card = self.cards[max(0, min(place, len(self.cards) - 1))]
        card.setFocus()
        self._bring_into_view(card)

    def focusNextPrevChild(self, forward: bool) -> bool:
        self.step(1 if forward else -1)
        return True

    # -- along the rope ----------------------------------------------------

    def _length(self) -> int:
        return sum(card.width() + GAP for card in self.cards) - GAP

    def _arrange(self) -> None:
        self._offset = max(0, min(self._offset, self._furthest()))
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

    def pull(self, by: int) -> None:
        was = self._offset
        self._offset = max(0, min(self._offset + by, self._furthest()))
        if self._offset != was:
            self._arrange()
            self._sway.start(-_PULLED if by > 0 else _PULLED)

    def _bring_into_view(self, card: HungCard) -> None:
        left, right = card.x() - EDGE, card.x() + card.width() + EDGE
        if left < 0:
            self.pull(left)
        elif right > self.width():
            self.pull(right - self.width())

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

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # Their size follows this one's.
        self.hang([card.entry for card in self.cards])

    def wheelEvent(self, event: QWheelEvent) -> None:
        turned = event.angleDelta()
        self.pull(-(turned.y() or turned.x()))
        event.accept()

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
            painter.drawText(0, below, self.width(), _NOTE_H, middle, _EMPTY)
        painter.drawText(0, self.height() - 2 * _NOTE_H, self.width(), _NOTE_H, middle, _HINT)
        painter.end()
