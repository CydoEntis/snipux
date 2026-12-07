"""Two of the recents compared, off the UI thread: reading a saved one from
its file and comparing two screenshots each take longer than a frame."""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial

from PyQt6 import sip
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QImage

from snipux import compare, log
from snipux.worker import Worker

from ..entries import Entry, picture_of, taken_at


@dataclass(frozen=True)
class Compared:
    older: QImage
    newer: QImage
    differences: compare.Differences


class Comparing(QObject):
    """One comparison at a time: asking again, or stopping, drops the answer
    to what was asked before."""

    done = pyqtSignal(object)   # a Compared, or None where one could not be read

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._worker: Worker | None = None
        self._asked = 0

    def start(self, entries: list[Entry]) -> None:
        older, newer = sorted(entries, key=taken_at)
        self._asked += 1
        if self._worker is None:
            self._worker = Worker("snipux-compare")
        self._worker.run(partial(_compared, older, newer), partial(self._on_compared, self._asked))

    def stop(self) -> None:
        self._asked += 1
        if self._worker is not None:
            self._worker.stop()
            self._worker = None

    def _on_compared(self, asked: int, found: Compared | None, error: Exception | None) -> None:
        if asked != self._asked or sip.isdeleted(self):
            return
        if error is not None:
            log.note(f"Note: could not compare two pictures: {error!r}")
        self.done.emit(found if error is None else None)


def _compared(older: Entry, newer: Entry) -> Compared | None:
    """Worker thread."""
    pictures = picture_of(older), picture_of(newer)
    if None in pictures:
        return None
    return Compared(*pictures, compare.compare(*pictures))
