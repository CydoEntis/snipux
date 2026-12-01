"""What can hang on the line: a copy, or a saved file."""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Union

from PyQt6.QtGui import QImage, QImageReader

from .. import output
from .thumbnails import VIDEO_SUFFIXES, saved_thumbnail

Entry = Union[output.CopiedItem, Path]


def on_the_line(copied: list[output.CopiedItem], saved: list[Path]) -> list[Entry]:
    """Both lists as one, newest first. A saved file that was also copied is
    there once, as the file."""
    copies = [item for item in copied if item.kind != "file" or item.value not in saved]
    return sorted([*copies, *saved], key=taken_at, reverse=True)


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
    return None if text_of(entry) is not None else entry.value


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
        return "Copied text"
    return f"Copied picture, {entry.value.width()} × {entry.value.height()}"


def caption_of(entry: Entry) -> str:
    kept = "Saved" if isinstance(entry, Path) else "Copied"
    return f"{kept}  ·  {when(taken_at(entry))}"


def when(moment: datetime.datetime) -> str:
    if moment.date() == datetime.date.today():
        return moment.strftime("%H:%M")
    return moment.strftime("%b %d, %H:%M")
