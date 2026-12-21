"""What there is to show: a copy, or a saved file."""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Union

from PySide6.QtCore import QLocale
from PySide6.QtGui import QImage, QImageReader

from .. import output
from ..i18n import language, tr
from .thumbnails import VIDEO_SUFFIXES, saved_thumbnail

Entry = Union[output.CopiedItem, Path]


def newest_first(copied: list[output.CopiedItem], saved: list[Path]) -> list[Entry]:
    """Both lists as one, newest first. A saved file that was also copied is
    there once, as the file."""
    copies = [
        item for item in copied
        if item.saved_as not in saved and (item.kind != "file" or item.value not in saved)
    ]
    return sorted([*copies, *saved], key=taken_at, reverse=True)


# How many are kept, pinned ones aside.
RECENT_MOST = 100


def everything(
    copied: list[output.CopiedItem], saved: list[Path], pinned: list[Entry]
) -> list[Entry]:
    """The newest `RECENT_MOST`, and every pinned one however old, newest
    first."""
    files = [entry for entry in pinned if isinstance(entry, Path)]
    listed = newest_first(copied, [*saved, *(path for path in files if path not in saved)])
    recent = [entry for entry in listed if entry not in files][:RECENT_MOST]
    others = [entry for entry in pinned if entry not in files]
    return sorted(
        [*recent, *(entry for entry in listed if entry in files), *others],
        key=taken_at, reverse=True,
    )


def as_listed(entry: Entry | None, entries: list[Entry]) -> Entry | None:
    """`entry` as it is in `entries`: a copy that has since been saved is
    there as its file."""
    if entry in entries:
        return entry
    saved_as = getattr(entry, "saved_as", None)
    return saved_as if saved_as in entries else entry


def taken_at(entry: Entry) -> datetime.datetime:
    if isinstance(entry, output.CopiedItem):
        return entry.copied_at
    try:
        return datetime.datetime.fromtimestamp(entry.stat().st_mtime)
    except OSError:
        return datetime.datetime.min


def file_of(entry: Entry) -> Path | None:
    if isinstance(entry, Path):
        return entry
    return entry.value if entry.kind == "file" else None


def text_of(entry: Entry) -> str | None:
    if isinstance(entry, Path) or entry.kind != "text":
        return None
    return entry.value


def is_recording(entry: Entry) -> bool:
    path = file_of(entry)
    return path is not None and path.suffix.lower() in VIDEO_SUFFIXES


def thumbnail_of(entry: Entry) -> QImage | None:
    """Enough of a picture to hang up."""
    path = file_of(entry)
    if path is not None:
        return saved_thumbnail(path)
    if text_of(entry) is not None:
        return None
    # A pinned picture is on disk, and a small copy of it will do.
    stored = getattr(entry, "stored", None)
    return entry.value if stored is None else saved_thumbnail(stored)


def size_of(entry: Entry) -> tuple[int, int] | None:
    """Width and height in the picture's own pixels, without decoding it."""
    path = file_of(entry)
    if path is not None:
        size = QImageReader(str(path)).size()
        return (size.width(), size.height()) if size.isValid() else None
    if text_of(entry) is not None:
        return None
    if getattr(entry, "stored", None) is not None:
        return entry.size
    return entry.value.width(), entry.value.height()


def picture_of(entry: Entry) -> QImage | None:
    """The whole of it, read from its file if it has one."""
    path = file_of(entry)
    if path is None:
        return None if text_of(entry) is not None else entry.value
    if is_recording(entry):
        return None
    image = QImageReader(str(path)).read()
    return None if image.isNull() else image


def name_of(entry: Entry) -> str:
    path = file_of(entry)
    if path is not None:
        return path.name
    if text_of(entry) is not None:
        return tr("Copied text")
    width, height = size_of(entry)
    return tr("Copied picture, {width} × {height}", width=width, height=height)


def when(moment: datetime.datetime) -> str:
    if moment.date() == datetime.date.today():
        return moment.strftime("%H:%M")
    # The month's name from Qt, in the language in use: strftime's is the C
    # locale's, English whatever snipux speaks.
    month = QLocale(language()).monthName(moment.month, QLocale.FormatType.ShortFormat)
    return tr(
        "{month} {day}, {time}",
        month=month, day=f"{moment.day:02d}", time=moment.strftime("%H:%M"),
    )
