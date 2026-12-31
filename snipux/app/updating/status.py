"""Telling the user where an update has got to."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Signal

from snipux.app.notices import Notices
from snipux.app.updating.stages import Stage
from snipux.app.windows import present
from snipux.webui import let_it_draw

if TYPE_CHECKING:
    from snipux.app.updating.window import UpdateWindow


class UpdateStatus(QObject):
    """The update window while it is open, and the tray's notices while it
    is not: closing it stops nothing."""

    # An `Offer` the user took.
    accepted = Signal(object)

    def __init__(self, notices: Notices):
        super().__init__()
        self._notices = notices
        self._stage: Stage | None = None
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

    def show(self, stage: Stage) -> None:
        self._stage = stage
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
        if self.is_open:
            self.window.show_progress(received, total)
