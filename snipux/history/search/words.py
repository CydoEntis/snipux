"""The words in what was copied and saved."""

from __future__ import annotations

from functools import partial
from typing import Callable, Hashable

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QImage

from snipux import sensitive
from snipux.worker import Worker

from ..entries import Entry, file_of, is_recording, picture_of, text_of

Recognize = Callable[[QImage], list[list[sensitive.RecognizedWord]]]


class WordIndex(QObject):
    """Read as they are first searched, one at a time and never on the UI
    thread. In memory and nowhere else: a copy is not written down, and
    neither is what it says."""

    changed = pyqtSignal()

    def __init__(self, recognize: Recognize | None, parent: QObject | None = None):
        """`recognize` is None where nothing here reads words."""
        super().__init__(parent)
        self._recognize = recognize
        self._words: dict[Hashable, str] = {}
        self._unread: list[Entry] = []
        self._worker: Worker | None = None
        self._reading: Hashable | None = None

    @property
    def can_read(self) -> bool:
        return self._recognize is not None

    @property
    def is_reading(self) -> bool:
        return self._reading is not None or bool(self._unread)

    def words_of(self, entry: Entry) -> str:
        return self._words.get(_key(entry), "")

    def read(self, entries: list[Entry]) -> None:
        """Those that have not been, and forget any that are not among them."""
        if not self.can_read:
            return
        readable = {_key(entry): entry for entry in entries if _is_picture(entry)}
        self._words = {key: self._words[key] for key in readable if key in self._words}
        self._unread = [
            entry for key, entry in readable.items()
            if key not in self._words and key != self._reading
        ]
        self._read_next()

    def stop(self) -> None:
        self._unread = []
        self._let_go()

    def _read_next(self) -> None:
        if self._reading is not None:
            return
        if not self._unread:
            self._let_go()
            return
        entry = self._unread.pop(0)
        if self._worker is None:
            self._worker = Worker("snipux-search")
        self._reading = _key(entry)
        self._worker.run(
            partial(_words_in, entry, self._recognize), partial(self._on_read, self._reading)
        )

    def _on_read(self, key: Hashable, words: str | None, _error: Exception | None) -> None:
        # One that cannot be read is not tried at every letter typed.
        self._words[key] = words or ""
        self._reading = None
        self._read_next()
        self.changed.emit()

    def _let_go(self) -> None:
        if self._worker is not None:
            self._worker.stop()
            self._worker = None


def _is_picture(entry: Entry) -> bool:
    return text_of(entry) is None and not is_recording(entry)


def _key(entry: Entry) -> Hashable:
    """A file edited since is another picture."""
    path = file_of(entry)
    if path is None:
        return entry
    try:
        return path, path.stat().st_mtime_ns
    except OSError:
        return path, 0


def _words_in(entry: Entry, recognize: Recognize) -> str:
    """Worker thread."""
    picture = picture_of(entry)
    if picture is None:
        return ""
    return " ".join(word.text for line in recognize(picture) for word in line)
