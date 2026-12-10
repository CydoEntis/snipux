"""The cards of one view, one of them selected."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from .card import Card, Context
from .entries import Entry
from .metrics import EMPTY


class Rail(QWidget):
    """What the clothesline, the grid and the stack have in common. Each says
    how its cards are made, where they go and how one is brought into view."""

    opened = Signal(object)             # an Entry, to be looked at
    clicked = Signal(object)            # an Entry
    acted = Signal(object, object)      # an Action, an Entry
    dragged = Signal(object)            # an Entry
    picked = Signal(object)             # an Entry
    scrolled = Signal()                 # what is in view changed

    # How dark what is behind it is.
    SCRIM_ALPHA = 0.0
    # Whether the bar over the top of the screen goes with it.
    HAS_TOP_BAR = True
    # Whether the desktop showing through it is blurred.
    BLURS_BEHIND = True

    def __init__(self, context: Context, parent: QWidget):
        super().__init__(parent)
        self.context = context
        self.cards: list[Card] = []
        self.selected: Entry | None = None
        # Said where there is nothing on it.
        self.empty = EMPTY
        self._picks: list[Entry] = []

    # -- what each one says for itself -------------------------------------

    def _make_card(self, entry: Entry, place: int) -> Card:
        raise NotImplementedError

    def _arrange(self) -> None:
        """Put every card where it goes."""
        raise NotImplementedError

    def _reveal(self, card: Card) -> None:
        """Bring all of `card` into view."""
        raise NotImplementedError

    def drop_in(self) -> None:
        """As it is put up."""

    def count_text(self) -> str:
        from ..i18n import ntr

        return ntr("{n} item", "{n} items", len(self.cards))

    # -- what is on it -----------------------------------------------------

    @property
    def entries(self) -> list[Entry]:
        return [card.entry for card in self.cards]

    def hang(self, entries: list[Entry], *, falls: bool = True) -> None:
        """`falls`: what is no longer there was thrown away, and is seen to
        go. The one selected stays so; if it has gone, the next along is."""
        place = self._place_of(self.selected)
        for card in self.cards:
            card.hide()
            # Not now: one of them may be what asked for this.
            card.deleteLater()
        self.cards = [self._add(entry, n) for n, entry in enumerate(entries)]
        self.show_picked(self._picks)
        self._arrange()
        if self.selected not in entries and entries:
            self.selected = entries[min(place or 0, len(entries) - 1)]
        self._mark_selected()

    def _add(self, entry: Entry, place: int) -> Card:
        card = self._make_card(entry, place)
        card.clicked.connect(self._on_clicked)
        card.opened.connect(self._on_opened)
        card.acted.connect(self._on_acted)
        card.dragged.connect(self._on_dragged)
        card.picked.connect(self._on_picked)
        card.show()
        return card

    # `sender()`, because a lambda holding this, kept by a card on it, is a
    # cycle Python cannot see into.

    def _on_clicked(self) -> None:
        entry = self.sender().entry
        self.select(entry)
        self.clicked.emit(entry)

    def _on_opened(self) -> None:
        self.opened.emit(self.sender().entry)

    def _on_acted(self, action) -> None:
        self.acted.emit(action, self.sender().entry)

    def _on_dragged(self) -> None:
        self.dragged.emit(self.sender().entry)

    def _on_picked(self) -> None:
        self.picked.emit(self.sender().entry)

    def show_picked(self, picks: list[Entry]) -> None:
        """In the order they were picked in."""
        self._picks = picks
        for card in self.cards:
            card.show_picked(picks.index(card.entry) + 1 if card.entry in picks else None)

    def repaint_cards(self) -> None:
        for card in self.cards:
            card.update()

    # -- which one is selected ---------------------------------------------

    def _place_of(self, entry: Entry | None) -> int | None:
        return next(
            (n for n, card in enumerate(self.cards) if card.entry == entry), None
        )

    def card_of(self, entry: Entry) -> Card | None:
        place = self._place_of(entry)
        return None if place is None else self.cards[place]

    def current(self) -> Entry | None:
        return self.selected if self._place_of(self.selected) is not None else None

    def select(self, entry: Entry) -> None:
        card = self.card_of(entry)
        if card is None:
            return
        self.selected = entry
        self._mark_selected()
        self._reveal(card)

    def reveal_selected(self) -> None:
        card = self.card_of(self.selected)
        if card is not None:
            self._reveal(card)

    def _mark_selected(self) -> None:
        for card in self.cards:
            card.set_selected(card.entry == self.selected)

    def step(self, by: int) -> None:
        if not self.cards:
            return
        place = self._place_of(self.selected)
        place = 0 if place is None else place + by
        self.select(self.cards[max(0, min(place, len(self.cards) - 1))].entry)

    def step_row(self, by: int) -> None:
        """Up or down: where there are no rows, the one before or after."""
        self.step(by)
