"""Cards one after another, pulled along where there are more than fit."""

from __future__ import annotations

from PyQt6.QtCore import QRect, pyqtSignal
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtWidgets import QWidget

from .card import Card
from .entries import Entry
from .metrics import EMPTY


class Rail(QWidget):
    """What the clothesline and the stack have in common. One of them says how
    its cards are made and where they go."""

    opened = pyqtSignal(object)             # an Entry
    acted = pyqtSignal(object, object)      # an Action, an Entry
    dragged = pyqtSignal(object)            # an Entry
    picked = pyqtSignal(object)             # an Entry

    # How dark what is behind it is.
    SCRIM_ALPHA = 0.0

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.cards: list[Card] = []
        self._offset = 0
        # Said where there is nothing on it.
        self.empty = EMPTY
        self._picks: list[Entry] = []
        self._search: QWidget | None = None
        self._bar: QWidget | None = None

    # -- what each one says for itself -------------------------------------

    def _make_card(self, entry: Entry, place: int) -> Card:
        raise NotImplementedError

    def _arrange(self) -> None:
        """Put every card where `_offset` has it."""
        raise NotImplementedError

    def _furthest(self) -> int:
        """The most it can be pulled."""
        raise NotImplementedError

    def _out_of_view(self, card: Card) -> int:
        """How far it has to be pulled for all of `card` to show."""
        raise NotImplementedError

    def _on_pulled(self, by: int) -> None:
        pass

    def drop_in(self) -> None:
        """As it is put up."""

    # -- what is on it -----------------------------------------------------

    def hang(self, entries: list[Entry], *, falls: bool = True) -> None:
        """`falls`: what is no longer there was thrown away, and is seen to go."""
        kept = self.current()
        place = 0 if kept is None else [card.entry for card in self.cards].index(kept)
        for card in self.cards:
            card.hide()
            # Not now: one of them may be what asked for this.
            card.deleteLater()
        self.cards = [self._add(entry, n) for n, entry in enumerate(entries)]
        self._offset = max(0, min(self._offset, self._furthest()))
        self.show_picked(self._picks)
        self._arrange()
        if kept is not None and self.cards:
            self._hold(entries.index(kept) if kept in entries else place)

    def _add(self, entry: Entry, place: int) -> Card:
        card = self._make_card(entry, place)
        card.opened.connect(self._on_opened)
        card.acted.connect(self._on_acted)
        card.dragged.connect(self._on_dragged)
        card.picked.connect(self._on_picked)
        card.show()
        return card

    # `sender()`, because a lambda holding this, kept by a card on it, is a
    # cycle Python cannot see into.

    def _on_opened(self) -> None:
        self.opened.emit(self.sender().entry)

    def _on_acted(self, action) -> None:
        self.acted.emit(action, self.sender().entry)

    def _on_dragged(self) -> None:
        self.dragged.emit(self.sender().entry)

    def _on_picked(self) -> None:
        self.picked.emit(self.sender().entry)

    # -- which are picked --------------------------------------------------

    def show_picked(self, picks: list[Entry]) -> None:
        """In the order they were picked in."""
        self._picks = picks
        for card in self.cards:
            number = picks.index(card.entry) + 1 if card.entry in picks else None
            card.show_picked(number, among=bool(picks))

    # -- what is on it besides its cards -----------------------------------

    def carry(self, search: QWidget, bar: QWidget) -> None:
        self._search, self._bar = search, bar
        for widget in (search, bar):
            widget.setParent(self._carrier())
        search.show()

    def _carrier(self) -> QWidget:
        return self

    def _search_rect(self) -> QRect:
        """In the carrier."""
        raise NotImplementedError

    def _bar_bottom(self) -> int:
        raise NotImplementedError

    def place_carried(self) -> None:
        if self._search is None:
            return
        self._search.setGeometry(self._search_rect())
        self._search.raise_()
        self._bar.keep_to(self._carrier().width() / 2, self._bar_bottom())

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
        self.pull(self._out_of_view(card))

    def focusNextPrevChild(self, forward: bool) -> bool:
        self.step(1 if forward else -1)
        return True

    # -- pulling it along --------------------------------------------------

    def pull(self, by: int) -> None:
        was = self._offset
        self._offset = max(0, min(self._offset + by, self._furthest()))
        if self._offset != was:
            self._arrange()
            self._on_pulled(by)

    # -- events ------------------------------------------------------------

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # Their size follows this one's.
        self.hang([card.entry for card in self.cards])
        self.place_carried()

    def wheelEvent(self, event: QWheelEvent) -> None:
        turned = event.angleDelta()
        self.pull(-(turned.y() or turned.x()))
        event.accept()
