"""The clothesline: a rope with everything pegged to it."""

from __future__ import annotations

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QWheelEvent
from PySide6.QtWidgets import QWidget

from ..i18n import tr
from ..winchrome import ui_font
from .buttons import round_button
from .card import Context, card_height
from .dropping import Dropping
from .entries import Entry
from .falling import Falling
from .glide import Glide
from .hungcard import HungCard
from .linemetrics import metrics_for
from .metrics import (
    ARROW, ARROW_EDGE, CARD_BELOW_ROPE, PEG_ABOVE, PEG_DROP, PEG_DROPS, SCRIM_ALPHA,
    TEXT_QUIET,
)
from .rail import Rail
from .rope import paint_rope
from .sway import Sway
from .wheeling import Wheeling

# Degrees. Much more and a wide card's corners swing out of its widget.
_PUT_UP, _PULLED = 1.2, 0.8


class Line(Rail):
    """Cards along a rope. A wheel or touchpad moves it as it turns; it
    always comes to rest with a card at the left."""

    SCRIM_ALPHA = SCRIM_ALPHA

    # Rolled up, by the page that was asked to with `is_leaving`.
    left = Signal()

    def __init__(self, context: Context, parent: QWidget):
        super().__init__(context, parent)
        self.is_leaving = False
        # Which card is at the left.
        self.first = 0
        self._sway = Sway(self)
        self._sway.swung.connect(self._swing)
        self._dropping = Dropping(self)
        self._dropping.moved.connect(self._arrange)
        self._glide = Glide(self)
        self._glide.moved.connect(self._arrange)
        self._wheeling = Wheeling(self)
        self._wheeling.settled.connect(self.scroll_to)
        self._falling = Falling(self)
        self.left_arrow = round_button("left", tr("Earlier"), self)
        self.left_arrow.clicked.connect(self._on_left)
        self.right_arrow = round_button("right", tr("More"), self)
        self.right_arrow.clicked.connect(self._on_right)

    def _make_card(self, entry: Entry, place: int) -> HungCard:
        return HungCard(entry, self.context, place, metrics_for(self.size()).card, self)

    def hang(self, entries: list[Entry], *, falls: bool = True) -> None:
        if falls and self.isVisible() and not self._dropping.is_running():
            for card in self.cards:
                if card.entry not in entries:
                    self._falling.let_go(card)
        super().hang(entries, falls=falls)
        self.scroll_to(self.first, glide=False)
        self._falling.raise_()

    def count_text(self) -> str:
        if not self.cards:
            return super().count_text()
        last = min(len(self.cards), self.first + self._in_view())
        return tr(
            "{first}–{last} of {total}",
            first=self.first + 1, last=last, total=len(self.cards),
        )

    # -- along the rope ----------------------------------------------------

    def _in_view(self) -> int:
        return metrics_for(self.size()).in_view(self.width())

    def _last_first(self) -> int:
        return max(0, len(self.cards) - self._in_view())

    def scroll_to(self, first: int, *, glide: bool = True) -> None:
        """So that card `first` is at the left, or as near as the end allows."""
        self._wheeling.stop()
        first = max(0, min(first, self._last_first()))
        there = first * metrics_for(self.size()).step
        if glide and self.isVisible():
            self._glide.to(there)
        else:
            self._glide.jump(there)
        self._come_to(first)
        self.scrolled.emit()

    def _come_to(self, first: int) -> None:
        """Card `first` at the left, or nearest it, as far as the counts and
        the arrows go."""
        if first != self.first and self.isVisible():
            self._sway.start(-_PULLED if first > self.first else _PULLED)
        self.first = first
        self._place_arrows()

    def _reveal(self, card: HungCard) -> None:
        place = self.cards.index(card)
        if place < self.first:
            self.scroll_to(place)
        elif place >= self.first + self._in_view():
            self.scroll_to(place - self._in_view() + 1)

    def _pegs(self) -> list[QPointF]:
        """Where each peg meets the rope, in this widget."""
        at = metrics_for(self.size())
        left = at.lead + at.card / 2 - self._glide.at
        return [
            QPointF(left + n * at.step, at.top + PEG_DROP + PEG_DROPS[n % len(PEG_DROPS)])
            for n in range(len(self.cards))
        ]

    def _arrange(self) -> None:
        for place, (card, peg) in enumerate(zip(self.cards, self._pegs())):
            y = peg.y() + CARD_BELOW_ROPE - PEG_ABOVE
            y -= (y + card.height()) * self._dropping.up(place)
            card.move(round(peg.x() - card.width() / 2), round(y))
        self.update()

    def _place_arrows(self) -> None:
        at = metrics_for(self.size())
        middle = at.top + PEG_DROP + CARD_BELOW_ROPE + card_height(at.card) // 2
        self.left_arrow.move(ARROW_EDGE, middle - ARROW // 2)
        self.right_arrow.move(self.width() - ARROW_EDGE - ARROW, middle - ARROW // 2)
        self.left_arrow.setVisible(self.first > 0)
        self.right_arrow.setVisible(self.first < self._last_first())
        self.left_arrow.raise_()
        self.right_arrow.raise_()

    def _on_left(self) -> None:
        self.scroll_to(self.first - self._in_view())

    def _on_right(self) -> None:
        self.scroll_to(self.first + self._in_view())

    def _swing(self, degrees: float) -> None:
        for card in self.cards:
            card.set_swing(degrees)

    # -- events ------------------------------------------------------------

    def wheelEvent(self, event: QWheelEvent) -> None:
        step = metrics_for(self.size()).step
        aim = self._wheeling.turn(event, self._glide.at, step, self._last_first() * step)
        self._glide.follow(aim)
        nearest = max(0, min(round(aim / step), self._last_first()))
        if nearest != self.first:
            self._come_to(nearest)
            self.scrolled.emit()
        event.accept()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sway.start(_PUT_UP)

    def drop_in(self) -> None:
        self._dropping.start()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._falling.resize(self.size())
        # Their size follows this one's.
        self.hang(self.entries, falls=False)
        self.reveal_selected()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._sway.stop()
        self._dropping.stop()
        self._falling.stop()
        self.scroll_to(self.first, glide=False)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        at = metrics_for(self.size())
        paint_rope(painter, self._pegs(), self.width(), at.top)
        if not self.cards:
            painter.setPen(QColor(TEXT_QUIET))
            painter.setFont(ui_font(14.0, 500))
            below = at.top + 90
            painter.drawText(0, below, self.width(), 40, Qt.AlignmentFlag.AlignCenter, self.empty)
        painter.end()

