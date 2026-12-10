"""The one card on screen, if there is one."""

from __future__ import annotations

import gc
from typing import Callable

from PySide6.QtCore import QEventLoop, QRectF, QTimer
from PySide6.QtWidgets import QApplication

from snipux import platform, setup_desktop

from .card import ResultCard
from .content import CardContent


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
        self.card: ResultCard | None = None

    def available(self) -> bool:
        """Whether a card is how a capture is confirmed just now. Where it is
        not, the caller notifies as it otherwise would."""
        return (
            platform.current.shows_result_card()
            and setup_desktop.load_confirmations()
            and not self._blocked()
        )

    def show(self, content: CardContent, near: QRectF | None = None) -> ResultCard | None:
        """Replace whatever card is up. None where one cannot be shown."""
        if not self.available():
            return None
        usable = self._usable_area(near)
        if usable is None:
            return None
        self.close()
        card = ResultCard(content)
        if not platform.current.show_result_card(card, card.rect_in(usable)):
            card.close()
            return None
        platform.current.exclude_from_capture(card)
        card.closed.connect(self._forget)
        self.card = card
        card.start()
        return card

    def close(self) -> None:
        """Off the screen before this returns, as far as Qt can say: the
        next thing may be a screenshot."""
        if self.card is None:
            return
        self.card.close()
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)

    def _forget(self) -> None:
        self.card = None
        QTimer.singleShot(0, gc.collect)
