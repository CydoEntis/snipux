"""Which of the recents are picked."""

from __future__ import annotations

from snipux.combo import MOST

from ..entries import Entry, is_recording, text_of


def can_be_picked(entry: Entry) -> bool:
    return text_of(entry) is None and not is_recording(entry)


class Picked:
    """In the order they were, which is the order they are joined in."""

    def __init__(self):
        self.entries: list[Entry] = []

    def toggle(self, entry: Entry) -> None:
        if entry in self.entries:
            self.entries.remove(entry)
        elif can_be_picked(entry) and len(self.entries) < MOST:
            self.entries.append(entry)

    def keep_only(self, entries: list[Entry]) -> None:
        self.entries = [entry for entry in self.entries if entry in entries]

    def clear(self) -> None:
        self.entries = []

    def number_of(self, entry: Entry) -> int | None:
        return self.entries.index(entry) + 1 if entry in self.entries else None
