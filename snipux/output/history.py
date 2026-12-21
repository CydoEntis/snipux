"""Copy history: the last few things Snipux put on the clipboard."""

from __future__ import annotations

import datetime
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

from PySide6.QtGui import QImage

# The last few things snipux put on the clipboard, so a snip
# that was only ever copied -- never saved -- can be copied again after
# something else has replaced it. Held in memory and nowhere else: a
# screenshot can carry a password or a private message, and writing every
# copy to disk without being asked would keep it long after the user
# thought it was gone. Quitting snipux forgets all of it.
COPY_HISTORY_MAX = 100
# And no more pixels than this, whatever the count. Each picture is kept at
# full resolution -- 33 MB for a 4K desktop, 59 MB for a 5K one -- so a
# hundred of them would be gigabytes held until quit. This is room for eight
# 4K desktops, thirty 1080p ones, or a great many ordinary region snips.
COPY_HISTORY_MAX_BYTES = 256 * 1024 * 1024


@dataclass(frozen=True, eq=False)
class CopiedItem:
    """One copy, as it went to the clipboard. `kind` says which of the
    three copy functions made it, and so what `value` is: a QImage
    for "image", a str for "text", a Path for "file". `saved_as` is the
    file a picture was written to as it was copied. `window` is the title of
    the window it was taken of, `duration` how long a recording runs, and
    `pin_id` the pinned capture it is a copy of."""

    kind: str
    value: QImage | str | Path
    copied_at: datetime.datetime
    saved_as: Path | None = None
    window: str = ""
    duration: str = ""
    pin_id: str = ""


class PinnedCopy(CopiedItem):
    """Something copied and then pinned, so it is on disk after all. A
    picture is only read from `stored` when it is asked for."""

    def __init__(
        self, pin_id: str, kind: str, copied_at: datetime.datetime, *,
        stored: Path | None = None, text: str = "", window: str = "",
        duration: str = "", size: tuple[int, int] = (0, 0),
    ):
        # Frozen, and `value` is a property here rather than a field.
        for name, held in (
            ("kind", kind), ("copied_at", copied_at), ("saved_as", None),
            ("window", window), ("duration", duration), ("pin_id", pin_id),
            ("stored", stored), ("text", text), ("size", size), ("_image", None),
        ):
            object.__setattr__(self, name, held)

    @property
    def value(self) -> QImage | str | Path:
        if self.kind == "text":
            return self.text
        if self.kind == "file":
            return self.stored
        if self._image is None:
            object.__setattr__(self, "_image", QImage(str(self.stored)))
        return self._image

    def __repr__(self) -> str:
        return f"PinnedCopy({self.pin_id!r}, {self.kind!r})"


def describe_copy(
    item: CopiedItem, *, window: str = "", duration: str = "", saved_as: Path | None = None
) -> None:
    """Add what was only known after it was copied. In place: whoever holds
    the item goes on holding the same one."""
    for name, held in (("window", window), ("duration", duration), ("saved_as", saved_as)):
        if held:
            object.__setattr__(item, name, held)


def restore_copy(item: CopiedItem) -> None:
    """Back into the history, where its time puts it: one that was unpinned
    is a recent again."""
    place = sum(1 for each in _copy_history if each.copied_at > item.copied_at)
    _copy_history.insert(place, item)
    del _copy_history[COPY_HISTORY_MAX:]
    _notify_copy_history()


def keep_as_newest(item: CopiedItem) -> None:
    """`item` was copied again, and is still the capture it was: put it back
    in place of the one just made for it, with its own time."""
    if not _copy_history or item in _copy_history:
        return
    _copy_history[0] = item
    _notify_copy_history()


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


@contextmanager
def told_once() -> Iterator[None]:
    """Several changes that are one to whoever listens: told after the last.
    Told in between, an open Recents would show an item gone that is not."""
    global _copy_history_listener
    listener, _copy_history_listener = _copy_history_listener, None
    try:
        yield
    finally:
        _copy_history_listener = listener
        _notify_copy_history()


def remember(
    kind: str, value: QImage | str | Path, saved_as: Path | None = None, pin_id: str = ""
) -> None:
    # The same thing copied twice is one entry, moved to the top, not two:
    # otherwise copying a snip again from the history would push a second
    # copy of it in and the oldest real entry out.
    before = _take_same(kind, value)
    item = CopiedItem(kind, value, datetime.datetime.now(), saved_as, pin_id=pin_id)
    if before is not None:
        describe_copy(
            item, window=before.window, duration=before.duration,
            saved_as=saved_as or before.saved_as,
        )
    _copy_history.insert(0, item)
    del _copy_history[COPY_HISTORY_MAX:]
    # The newest is kept whatever its size: it is what was just copied, and
    # a history that cannot give back the last copy is not one.
    while _copy_history_bytes() > COPY_HISTORY_MAX_BYTES:
        older_pictures = [item for item in _copy_history[1:] if item.kind == "image"]
        if not older_pictures:
            break
        _copy_history.remove(older_pictures[-1])
    _notify_copy_history()


def _take_same(kind: str, value: QImage | str | Path) -> CopiedItem | None:
    """Out of the history, what already holds `value`."""
    for existing in _copy_history:
        if existing.kind == kind and existing.value == value:
            _copy_history.remove(existing)
            return existing
    return None


def _copy_history_bytes() -> int:
    """What the kept pictures weigh. Text and file references are not
    counted: next to one picture they are nothing."""
    return sum(
        item.value.sizeInBytes() for item in _copy_history if item.kind == "image"
    )


def _notify_copy_history() -> None:
    if _copy_history_listener is not None:
        _copy_history_listener()
