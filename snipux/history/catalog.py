"""What is known of each of the recents besides what it holds."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from .entries import Entry, file_of, name_of, text_of


class Catalog:
    """Which are pinned, what window each was taken of, how long a recording
    runs. Filled afresh each time the list is."""

    def __init__(self):
        self._pinned: list[Entry] = []
        self._details: Mapping[Path, tuple[str, str]] = {}
        # Of recordings nothing was written down for, as their posters are made.
        self._durations: dict[Path, str] = {}

    def fill(self, pinned: list[Entry], details: Mapping[Path, tuple[str, str]]) -> None:
        self._pinned = list(pinned)
        self._details = details

    def is_pinned(self, entry: Entry) -> bool:
        return entry in self._pinned

    def window_of(self, entry: Entry) -> str:
        if not isinstance(entry, Path):
            return entry.window
        return self._details.get(entry, ("", ""))[0]

    def title_of(self, entry: Entry) -> str:
        """The window it was taken of; failing that, its words or its name."""
        window = self.window_of(entry)
        if window:
            return window
        words = text_of(entry)
        if words is not None:
            return " ".join(words.split())[:80]
        path = file_of(entry)
        return path.stem if path is not None else name_of(entry)

    def duration_of(self, entry: Entry) -> str:
        if not isinstance(entry, Path) and entry.duration:
            return entry.duration
        path = file_of(entry)
        if path is None:
            return ""
        return self._details.get(path, ("", ""))[1] or self._durations.get(path, "")

    def note_duration(self, path: Path, milliseconds: int) -> None:
        minutes, seconds = divmod(round(milliseconds / 1000), 60)
        self._durations[path] = f"{minutes}:{seconds:02d}"
