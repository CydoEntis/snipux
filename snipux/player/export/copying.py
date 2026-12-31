"""A recording nothing was done to, written again somewhere else as it is."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from ...worker import start_thread
from .base import Export

_PIECE = 4 * 1024 * 1024


class _Copy(QObject):
    came = Signal(float)
    over = Signal(str)          # why not, or nothing

    def __init__(self, source: Path, part: Path):
        super().__init__()
        self._source = source
        self._part = part
        self.stopped = threading.Event()

    def run(self) -> None:
        why = ""
        try:
            self._copy()
        except OSError as error:
            why = error.strerror or str(error)
        if self.stopped.is_set():
            self._part.unlink(missing_ok=True)
        self.over.emit(why)

    def _copy(self) -> None:
        size, done = self._source.stat().st_size, 0
        with self._source.open("rb") as source, self._part.open("wb") as part:
            while not self.stopped.is_set() and (piece := source.read(_PIECE)):
                part.write(piece)
                done += len(piece)
                self.came.emit(done / max(1, size))


class CopyExport(Export):
    def __init__(self, source: Path, destination: Path, parent: QObject | None = None):
        super().__init__(destination, parent)
        self._copy = _Copy(source, self._part)
        self._stopped = self._copy.stopped
        self._copy.came.connect(self._on_came)
        self._copy.over.connect(self._on_over)

    def start(self) -> None:
        start_thread(self._copy, self._copy.run, "snipux-copy")

    def _on_came(self, fraction: float) -> None:
        if not self._done:
            self.progressed.emit(fraction)

    def _on_over(self, why: str) -> None:
        if self._done:
            return
        if why:
            self._fail(why)
        else:
            self._announce(self._part)

    def _shut_down(self) -> None:
        # It takes its own part away: Windows deletes no file that is open.
        self._stopped.set()
        super()._shut_down()
