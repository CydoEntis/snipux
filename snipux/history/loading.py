"""The pictures on the cards, read as the cards are first painted and never on
the UI thread: there can be a hundred of them, and a large PNG takes tens of
milliseconds each."""

from __future__ import annotations

from functools import partial

import shiboken6
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QImage

from ..worker import Worker
from .entries import Entry, file_of, is_recording, text_of, thumbnail_of
from .poster import Posters
from .thumbnails import cached_thumbnail

# As wide as a saved one's thumbnail is.
_EDGE = 640


class Thumbnails(QObject):
    """`of` answers at once, with None until there is something; `ready` says
    to paint again."""

    ready = Signal()
    # A recording's path, and how long it runs in milliseconds.
    timed = Signal(object, int)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        # Of what is only in memory. Saved files have a cache of their own.
        self._made: dict[Entry, QImage | None] = {}
        self._asked: set[Entry] = set()
        # Asked for, answered with nothing: not asked again at every repaint.
        self._without: set[Entry] = set()
        self._worker: Worker | None = None
        self._posters = Posters(self)
        self._posters.made.connect(self._on_poster)
        self._posters.timed.connect(self.timed)

    def of(self, entry: Entry) -> QImage | None:
        if text_of(entry) is not None:
            return None
        if entry in self._made:
            return self._made[entry]
        path = file_of(entry)
        cached = None if path is None else cached_thumbnail(path)
        if cached is None and entry not in self._without:
            self._ask(entry)
        return cached

    @property
    def is_reading(self) -> bool:
        return bool(self._asked)

    def stop(self) -> None:
        self._posters.stop()
        self._asked.clear()
        if self._worker is not None:
            self._worker.stop()
            self._worker = None

    def _ask(self, entry: Entry) -> None:
        if entry in self._asked:
            return
        if self._worker is None:
            self._worker = Worker("snipux-recents")
        self._asked.add(entry)
        self._worker.run(partial(_read, entry), partial(self._on_read, entry))

    def _on_read(self, entry: Entry, image: QImage | None, _error: Exception | None) -> None:
        if not shiboken6.isValid(self):
            return
        self._asked.discard(entry)
        if file_of(entry) is None:
            self._made[entry] = image
        elif image is None:
            self._without.add(entry)
            if is_recording(entry):
                self._posters.make([file_of(entry)])
        self.ready.emit()

    def _on_poster(self) -> None:
        self.ready.emit()


def _read(entry: Entry) -> QImage | None:
    """Worker thread."""
    image = thumbnail_of(entry)
    if image is None or max(image.width(), image.height()) <= _EDGE:
        return image
    return image.scaled(
        _EDGE, _EDGE, Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
