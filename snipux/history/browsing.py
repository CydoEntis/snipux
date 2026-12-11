"""Which of the recents there are, and which of them the search and the filter
let through."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from PySide6.QtCore import QObject, Signal

from ..i18n import tr
from .. import output
from .catalog import Catalog
from .entries import Entry, everything
from .grid import FILTERS, keeps
from .metrics import EMPTY, READING
from .search import WordIndex, matching


class Browsing(QObject):
    # What the search or the words read for it let through has changed.
    changed = Signal()

    def __init__(self, words: WordIndex, parent: QObject | None = None):
        super().__init__(parent)
        self.all: list[Entry] = []
        self.catalog = Catalog()
        self.wanted = ""
        self._words = words
        words.changed.connect(self._on_words)

    def fill(
        self, copied: list[output.CopiedItem], saved: list[Path], pinned: list[Entry],
        details: Mapping[Path, tuple[str, str]],
    ) -> None:
        self.catalog.fill(pinned, details)
        self.all = everything(copied, saved, pinned)

    def search(self, wanted: str) -> None:
        self.wanted = wanted
        if wanted.strip():
            self._words.read(self.all)
        self.changed.emit()

    def _on_words(self) -> None:
        if self.wanted.strip():
            self.changed.emit()

    def found(self) -> list[Entry]:
        return matching(self.all, self.wanted, self._words.words_of, self.catalog)

    def counts(self, found: list[Entry]) -> dict[str, int]:
        """How many of `found` each filter would show."""
        return {
            name: sum(1 for entry in found if keeps(name, entry, self.catalog))
            for name in FILTERS
        }

    def filtered(self, found: list[Entry], name: str) -> list[Entry]:
        return [entry for entry in found if keeps(name, entry, self.catalog)]

    def said_of_nothing(self) -> str:
        wanted = self.wanted.strip()
        if not wanted:
            return EMPTY
        if self._words.is_reading:
            return READING
        return tr("Nothing matches “{wanted}”.", wanted=wanted)

    def stop(self) -> None:
        self._words.stop()
