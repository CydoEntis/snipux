"""Deleting for good, once it can no longer be taken back."""

from __future__ import annotations

from pathlib import Path

from snipux import output
from snipux.app.recents.pinned import PinnedCaptures
from snipux.app.recents.saves import RecentSaves
from snipux.history import Entry


def remove(entry: Entry, saves: RecentSaves, pinned: PinnedCaptures) -> None:
    """A file goes to the trash. A copy is only taken off the list: what it
    refers to is not its."""
    if isinstance(entry, Path):
        # Kept, pin and all, if the trash will not have it.
        if saves.throw_away(entry):
            pinned.drop(entry)
            _forget_copies_of(entry)
    elif entry.pin_id:
        pinned.drop(entry)
    else:
        output.forget_copy(entry)


def _forget_copies_of(path: Path) -> None:
    """Or the copy made as it was saved would take its place."""
    for item in output.copy_history():
        if item.saved_as == path or (item.kind == "file" and item.value == path):
            output.forget_copy(item)
