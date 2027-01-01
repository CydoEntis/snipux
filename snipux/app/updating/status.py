"""Telling the user where an update has got to."""

from __future__ import annotations

import datetime
from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QLocale, QObject, QTime, Signal

from snipux import setup_desktop
from snipux.app.notices import Notices
from snipux.app.updating.stages import Stage
from snipux.app.updating.standing import Standing, standing
from snipux.app.windows import present
from snipux.webui import let_it_draw

if TYPE_CHECKING:
    from snipux.app.updating.window import UpdateWindow
    from snipux.resultcard import ResultCards


class UpdateStatus(QObject):
    """The update window while it is open, and a card or the tray's notices
    while it is not: closing it stops nothing."""

    # An `Offer` the user took.
    accepted = Signal(object)
    # The `Standing` is another one.
    changed = Signal()

    def __init__(
        self, notices: Notices, cards: ResultCards | None = None,
        on_update: Callable[[], None] = lambda: None,
    ):
        super().__init__()
        self._notices = notices
        self._cards = cards
        self._on_update = on_update
        # What there is to update to, or empty.
        self._version = ""
        self._checked_at = ""
        self._stage: Stage | None = None
        # Bytes of a download: those there are, and all of them or 0.
        self._progress = (0, 0)
        self.window: UpdateWindow | None = None

    @property
    def is_open(self) -> bool:
        return self.window is not None and self.window.isVisible()

    def open(self) -> None:
        if self.window is None:
            from snipux.app.updating.window import UpdateWindow
            from snipux.webui import dress

            self.window = UpdateWindow()
            dress(self.window, "update", window_has_the_keys=True)
            self.window.accepted.connect(self.accepted)
        if self._stage is not None and not self.is_open:
            self.window.show_stage(self._stage)
        present(self.window)

    @property
    def standing(self) -> Standing:
        return standing(self._stage, self._version, self._checked_at, *self._progress)

    @property
    def is_working(self) -> bool:
        return self._stage is not None and self._stage.working

    def answered(self, version: str) -> None:
        """A check came back, with `version` to update to or none."""
        self._version = version
        self._checked_at = QLocale().toString(
            QTime.currentTime(), QLocale.FormatType.ShortFormat
        )

    def forget(self) -> None:
        """What there was to update to is no longer on offer."""
        self._version = ""

    def offer(self, stage: Stage, *, asked: bool) -> None:
        """There is an update. One nobody `asked` about is told of once a day."""
        told = f"{self._version} {datetime.date.today().isoformat()}"
        if self.is_open:
            self.show(stage)
        elif not asked and setup_desktop.load_update_told() == told:
            self.note(stage)
        elif not self._show_card(stage):
            self.show(stage)
        setup_desktop.save_update_told(told)

    def _show_card(self, stage: Stage) -> bool:
        if self._cards is None:
            return False
        from snipux.app.updating.card import update_card

        if self._cards.show(update_card(self._version, self._on_update), always=True) is None:
            return False
        self.note(stage)
        return True

    def note(self, stage: Stage) -> None:
        """Remember where it has got to, and tell only Settings."""
        self._stage = stage
        self._progress = (0, 0)
        self.changed.emit()

    def show(self, stage: Stage) -> None:
        self.note(stage)
        if self.is_open:
            self.window.show_stage(stage)
            # Now, not on the next turn: what follows some stages keeps this
            # thread for seconds, or ends the process.
            self.window.repaint()
            if stage.working and stage.offer is None:
                let_it_draw(self.window)
        elif stage.notice:
            self._notices.say(stage.notice)

    def show_progress(self, received: int, total: int) -> None:
        if total and received * 100 // total != self._progress[0] * 100 // total:
            self._progress = (received, total)
            self.changed.emit()
        if self.is_open:
            self.window.show_progress(received, total)
