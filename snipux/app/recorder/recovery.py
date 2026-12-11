"""Recordings a previous run never saved."""

from __future__ import annotations

import datetime
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal

from snipux import log
from snipux.i18n import ntr, tr
from snipux.worker import start_thread
from snipux.app.notices import Notices
from snipux.app.recorder import takes


class TakeRecovery(QObject):
    """Moves recordings a previous run left behind, off the UI thread: the
    move is a copy whenever the two folders are on different disks, and
    nothing at startup should wait for gigabytes."""

    done = Signal(list)         # where each one was put

    def __init__(self, leftovers: list[Path]):
        super().__init__()
        self._leftovers = leftovers

    def start(self) -> None:
        # Not a daemon: quitting waits for a copy in progress.
        start_thread(self, self.run, "snipux-recover", daemon=False)

    def run(self) -> None:
        """Worker thread. Never touches a widget."""
        recovered = []
        for path in self._leftovers:
            try:
                recovered.append(_recover(path))
            except (OSError, ValueError, OverflowError) as exc:
                # Left where it is, for the next launch to try again.
                log.note(f"Note: {path} could not be recovered: {exc}")
        try:
            self.done.emit(recovered)
        except RuntimeError:
            # Quit while it ran; there is no one left to tell.
            pass


def _recover(path: Path) -> Path:
    folder = takes.recovered_folder()
    folder.mkdir(parents=True, exist_ok=True)
    # Dated by when it was recorded, not by this launch, and
    # never through the Settings pattern: a name that says
    # nothing of where it came from would not be recognised.
    recorded = datetime.datetime.fromtimestamp(path.stat().st_mtime)
    stem = f"Recovered recording {recorded:%Y-%m-%d %H-%M-%S}"
    destination = takes.free_path(folder, stem, path.suffix)
    takes.move_whole(path, destination)
    return destination


class LeftoverTakes:
    """What the sweep at startup found, until it has been recovered."""

    def __init__(self, notices: Notices, leftovers: list[Path]):
        self._notices = notices
        self._leftovers = leftovers
        self.recovery: TakeRecovery | None = None

    def recover(self) -> None:
        """Move them to where they can be found, and say so. Not at
        construction: the tray that says where they went has to exist by
        then."""
        leftovers, self._leftovers = self._leftovers, []
        if not leftovers:
            return
        self.recovery = TakeRecovery(leftovers)
        # Queued: emitted from the worker, delivered here.
        self.recovery.done.connect(
            self._on_recovered, Qt.ConnectionType.QueuedConnection
        )
        self.recovery.start()

    def _on_recovered(self, recovered: list) -> None:
        self.recovery = None
        if not recovered:
            return
        if len(recovered) == 1:
            self._notices.say(tr(
                "Snipux closed before a recording was saved. What there is of "
                "it is at {path}",
                path=recovered[0],
            ))
            return
        self._notices.say(ntr(
            "Snipux closed before recordings were saved. {n} file is in {folder}",
            "Snipux closed before recordings were saved. {n} files are in {folder}",
            len(recovered), folder=recovered[0].parent,
        ))
