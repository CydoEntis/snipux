"""Deleting, with a few seconds to take it back.

Nothing is touched until those are up: the capture is only left out of the
list. A quit inside them leaves it where it was.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from snipux.history import Entry

UNDO_MS = 4000


class PendingDeletes(QObject):
    """What has been deleted and can still be had back, latest last. Lives on
    after Recents has closed, so closing it does not cut the time short."""

    changed = Signal()

    def __init__(self, commit: Callable[[Entry], None]):
        super().__init__()
        self._commit = commit
        self._waiting: list[tuple[Entry, QTimer]] = []

    def add(self, entry: Entry) -> None:
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(self._on_time_up)
        self._waiting.append((entry, timer))
        timer.start(UNDO_MS)

    def undo(self) -> Entry | None:
        """The last one deleted, back again, or None if its time is up."""
        if not self._waiting:
            return None
        entry, timer = self._waiting.pop()
        timer.stop()
        return entry

    def hides(self, entry: Entry) -> bool:
        """Whether `entry` is deleted, or is a copy of a file that is."""
        gone = [each for each, _timer in self._waiting]
        if entry in gone:
            return True
        if isinstance(entry, Path):
            return False
        return entry.saved_as in gone or (entry.kind == "file" and entry.value in gone)

    def _on_time_up(self) -> None:
        timer = self.sender()
        for place, (entry, each) in enumerate(self._waiting):
            if each is timer:
                del self._waiting[place]
                self._commit(entry)
                self.changed.emit()
                return
