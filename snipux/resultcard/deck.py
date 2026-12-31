"""The one window the cards are stacked in, in a corner of a monitor."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QRegion
from PySide6.QtWidgets import QWidget

from snipux.rail import motion

from . import look
from .card import ResultCard

MOST = 3
EDGE = 24           # between a card and the edges of the usable area
STACK_GAP = 10
_IN_MS, _OUT_MS, _MOVE_MS = 260, 200, 280
_SLIDE = EDGE        # as far as there is room beside a card


class Deck(QWidget):
    """As big as `MOST` cards from the start, since no compositor but
    Windows' and X11's lets a program move or grow its own window. The empty
    part lets clicks through.

    `corner` is one of `setup_desktop.CARD_CORNERS`. The newest card is the
    one nearest the screen's edge.
    """

    def __init__(self, corner: str):
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.corner = corner
        self.cards: list[ResultCard] = []
        # Where each belongs, which one on its way there is not yet.
        self._places: dict[ResultCard, QPoint] = {}
        # Where it was asked to be, which Wayland does not report back.
        self.placed = QRect()
        self.resize(look.WIDTH + 2 * EDGE, _height())

    @property
    def at_top(self) -> bool:
        return self.corner.startswith("top")

    def rect_in(self, usable: QRectF) -> QRect:
        """Where the window goes in `usable` (logical, virtual-desktop)."""
        if self.corner.endswith("left"):
            x = usable.left()
        elif self.corner.endswith("right"):
            x = usable.right() - self.width()
        else:
            x = usable.center().x() - self.width() / 2
        y = usable.top() if self.at_top else usable.bottom() - self.height()
        return QRect(round(x), round(y), self.width(), self.height())

    def hold(self, cards: list[ResultCard]) -> None:
        """Show these, oldest first."""
        one_left = len(cards) < len(self.cards)
        self.cards = list(cards)
        for card in self.cards:
            if card.parentWidget() is not self:
                card.setParent(self)
        self._arrange(one_left)

    def enter(self, card: ResultCard) -> None:
        """Bring the newest in from the edge it sits by. One that has yet to
        be drawn comes in once it is (`webui.painted`)."""
        card.comes_in = self.entrance()
        motion.appear(card, card.comes_in)
        card.announce()

    def leave(self, card: ResultCard) -> None:
        motion.vanish(card, self.exit())

    def release(self) -> None:
        """Hand the cards back, to be shown again or dropped. The closed ones
        too: a save still being written may yet speak to its card, which must
        not have been deleted with this window."""
        direct = Qt.FindChildOption.FindDirectChildrenOnly
        for card in self.findChildren(ResultCard, options=direct):
            card.let_go()
            card.setParent(None)
        self.cards = []
        self._places = {}

    def entrance(self) -> motion.Motion:
        return self._by_the_edge(_IN_MS)

    def exit(self) -> motion.Motion:
        return self._by_the_edge(_OUT_MS)

    def _by_the_edge(self, ms: int) -> motion.Motion:
        """Between its place and the nearest edge of the screen."""
        if self.corner.endswith("right"):
            return motion.Motion(ms, dx=_SLIDE)
        if self.corner.endswith("left"):
            return motion.Motion(ms, dx=-_SLIDE)
        return motion.Motion(ms, dy=-_SLIDE if self.at_top else _SLIDE)

    def _arrange(self, one_left: bool) -> None:
        tall = look.height()
        self._places = {}
        for place, card in enumerate(reversed(self.cards)):
            away = EDGE + place * (tall + STACK_GAP)
            at = QPoint(EDGE, away if self.at_top else self.height() - away - tall)
            self._places[card] = at
            motion.glide(card, at, _MOVE_MS, gently=one_left)
            card.show()
        self._take_clicks_on_cards_only()
        self.update()

    def _take_clicks_on_cards_only(self) -> None:
        handle = self.windowHandle()
        if handle is None:
            return
        region = QRegion()
        for card in self.cards:
            region = region.united(QRect(self._places[card], card.size()))
        # The window's mask, which only limits input. An empty region would
        # mean no mask at all.
        handle.setMask(region if not region.isEmpty() else QRegion(0, 0, 1, 1))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._take_clicks_on_cards_only()


def _height() -> int:
    return 2 * EDGE + MOST * look.height() + (MOST - 1) * STACK_GAP
