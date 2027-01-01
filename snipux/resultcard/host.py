"""The cards there are, and the window they are in while on screen."""

from __future__ import annotations

import gc
from functools import partial
from typing import Callable

from PySide6.QtCore import QEventLoop, QRectF, QTimer
from PySide6.QtWidgets import QApplication

from snipux import platform, setup_desktop
from snipux.rail import motion
from snipux.webui import paint_with_entis

from .card import ResultCard
from .content import CardContent
from .deck import MOST, Deck


class ResultCards:
    """`usable_area` is the part of a monitor a card may go in, for the one
    nearest what it is about (logical, virtual-desktop; None where unknown).
    `blocked` says a card would end up in something being filmed."""

    def __init__(
        self,
        usable_area: Callable[[QRectF | None], QRectF | None],
        blocked: Callable[[], bool] = lambda: False,
    ):
        self._usable_area = usable_area
        self._blocked = blocked
        # Oldest first.
        self.cards: list[ResultCard] = []
        self.deck: Deck | None = None

    @property
    def card(self) -> ResultCard | None:
        """The newest."""
        return self.cards[-1] if self.cards else None

    @property
    def on_screen(self) -> bool:
        return self.deck is not None and self.deck.isVisible()

    def available(self) -> bool:
        """Whether a card is how a capture is confirmed just now. Where it is
        not, the caller notifies as it otherwise would."""
        return setup_desktop.load_confirmations() and self._possible()

    def _possible(self) -> bool:
        return platform.current.shows_result_card() and not self._blocked()

    def show(
        self, content: CardContent, near: QRectF | None = None, *, always: bool = False
    ) -> ResultCard | None:
        """Add a card to the stack, on the monitor `near` is on. None where
        one cannot be shown. `always` is for what is no confirmation, which
        Settings can switch off."""
        if not (self._possible() if always else self.available()):
            return None
        usable = self._usable_area(near)
        if usable is None:
            return None
        deck = self._deck_in(usable, setup_desktop.load_card_corner())
        if deck is None:
            return None
        card = ResultCard(content)
        paint_with_entis(card)
        card.closed.connect(partial(self._forget, card))
        self.cards.append(card)
        while len(self.cards) > MOST:
            self.cards[0].close()
        deck.hold(self.cards)
        deck.enter(card)
        return card

    def tuck(self) -> None:
        """Off the screen before this returns, as far as Qt can say: the
        next thing may be a screenshot. The cards go on counting, and any
        with time left come back under the next one."""
        if self.deck is None:
            return
        self._drop_deck()
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)

    def close(self) -> None:
        """Be done with all of them, off the screen before this returns."""
        self.tuck()
        for card in list(self.cards):
            card.close()

    def _deck_in(self, usable: QRectF, corner: str) -> Deck | None:
        """The window up already where it is still in the right place, and a
        new one otherwise."""
        deck = Deck(corner)
        rect = deck.rect_in(usable)
        if self.on_screen and self.deck.corner == corner and self.deck.placed == rect:
            return self.deck
        self._drop_deck()
        if not platform.current.show_result_card(deck, rect):
            deck.close()
            return None
        platform.current.exclude_from_capture(deck)
        deck.placed = rect
        self.deck = deck
        return deck

    def _drop_deck(self) -> None:
        deck, self.deck = self.deck, None
        if deck is not None:
            deck.release()
            deck.close()
            deck.deleteLater()

    def _forget(self, card: ResultCard) -> None:
        if card not in self.cards:
            return
        self.cards.remove(card)
        deck = self.deck
        if deck is not None and card in deck.cards:
            deck.leave(card)
            deck.hold(self.cards)
            if not self.cards:
                self._drop_once_gone(deck)
        QTimer.singleShot(0, gc.collect)

    def _drop_once_gone(self, deck: Deck) -> None:
        def drop() -> None:
            if self.deck is deck and not self.cards:
                self._drop_deck()

        if motion.ENABLED:
            QTimer.singleShot(deck.exit().ms, drop)
        else:
            drop()
