"""Copy history: the last few things Snipux put on the clipboard."""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PySide6.QtGui import QImage

# The last few things snipux put on the clipboard, so a snip
# that was only ever copied -- never saved -- can be copied again after
# something else has replaced it. Held in memory and nowhere else: a
# screenshot can carry a password or a private message, and writing every
# copy to disk without being asked would keep it long after the user
# thought it was gone. Quitting snipux forgets all of it.
COPY_HISTORY_MAX = 30
# And no more pixels than this, whatever the count. Each picture is kept at
# full resolution -- 33 MB for a 4K desktop, 59 MB for a 5K one -- so thirty
# of them would be a gigabyte and more held until quit. This is room for eight
# 4K desktops, thirty 1080p ones, or a great many ordinary region snips.
COPY_HISTORY_MAX_BYTES = 256 * 1024 * 1024


@dataclass(frozen=True, eq=False)
class CopiedItem:
    """One copy, as it went to the clipboard. `kind` says which of the
    three copy functions made it, and so what `value` is: a QImage
    for "image", a str for "text", a Path for "file". `saved_as` is the
    file a picture was written to as it was copied."""

    kind: str
    value: QImage | str | Path
    copied_at: datetime.datetime
    saved_as: Path | None = None


_copy_history: list[CopiedItem] = []
_copy_history_listener: Callable[[], None] | None = None


def copy_history() -> list[CopiedItem]:
    """Newest first."""
    return list(_copy_history)


def clear_copy_history() -> None:
    _copy_history.clear()
    _notify_copy_history()


def forget_copy(item: CopiedItem) -> None:
    if item in _copy_history:
        _copy_history.remove(item)
        _notify_copy_history()


def set_copy_history_listener(listener: Callable[[], None] | None) -> None:
    """Who to tell when the history changes -- the tray, so its menu is
    current even where GNOME never asks for it before opening it. One
    slot, not a list: there is one tray, and a new controller replacing an
    old one should not leave the old one still being called."""
    global _copy_history_listener
    _copy_history_listener = listener


def remember(kind: str, value: QImage | str | Path, saved_as: Path | None = None) -> None:
    # The same thing copied twice is one entry, moved to the top, not two:
    # otherwise copying a snip again from the history would push a second
    # copy of it in and the oldest real entry out.
    for existing in _copy_history:
        if existing.kind == kind and existing.value == value:
            _copy_history.remove(existing)
            break
    _copy_history.insert(0, CopiedItem(kind, value, datetime.datetime.now(), saved_as))
    del _copy_history[COPY_HISTORY_MAX:]
    # The newest is kept whatever its size: it is what was just copied, and
    # a history that cannot give back the last copy is not one.
    while _copy_history_bytes() > COPY_HISTORY_MAX_BYTES:
        older_pictures = [item for item in _copy_history[1:] if item.kind == "image"]
        if not older_pictures:
            break
        _copy_history.remove(older_pictures[-1])
    _notify_copy_history()


def _copy_history_bytes() -> int:
    """What the kept pictures weigh. Text and file references are not
    counted: next to one picture they are nothing."""
    return sum(
        item.value.sizeInBytes() for item in _copy_history if item.kind == "image"
    )


def _notify_copy_history() -> None:
    if _copy_history_listener is not None:
        _copy_history_listener()
