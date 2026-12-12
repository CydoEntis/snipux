"""Deleting saved replays once they are older than Settings says, where it
says to: at start, and once a day after. Only replays Snipux saved, in the
replays folder, ever go -- to the trash, where the desktop has one."""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QFile, QObject, QTimer

from snipux import setup_desktop
from snipux.replay.saved import tidy

_DAY_MS = 24 * 60 * 60 * 1000


def _to_trash(path: Path) -> None:
    moved = QFile.moveToTrash(str(path))
    # A bool, or (bool, where it went), by PySide6 version.
    if isinstance(moved, tuple):
        moved = moved[0]
    if moved:
        return
    path.unlink()


class ReplayTidying(QObject):
    def __init__(
        self,
        today: Callable[[], datetime.date] = datetime.date.today,
        remove: Callable[[Path], None] = _to_trash,
    ):
        super().__init__()
        self._today = today
        self._remove = remove
        self._timer = QTimer(self)
        self._timer.setInterval(_DAY_MS)
        self._timer.timeout.connect(self.tidy_now)

    def start(self) -> None:
        self.tidy_now()
        self._timer.start()

    def tidy_now(self) -> list[Path]:
        """What it deleted."""
        if not setup_desktop.load_replay_cleanup():
            return []
        saved = setup_desktop.load_saved_replays()
        kept, removed = tidy(
            saved, setup_desktop.load_replay_folder(),
            setup_desktop.load_replay_cleanup_days(), self._today(), self._remove,
        )
        if kept != saved:
            setup_desktop.save_saved_replays(kept)
        return removed
