"""The files the editor opens, and the pages they open in."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QImageReader

from .. import setup_desktop
from ..design import tokens
from ..player import PlayerWindow
from ..review import ReviewWindow
from ..winchrome import open_filter
from ..i18n import tr

FILE_FILTER = ";;".join(
    (
        open_filter(
            tr("Images and recordings"),
            tokens.EDITOR_IMAGE_SUFFIXES + tokens.EDITOR_RECORDING_SUFFIXES,
        ),
        open_filter(tr("Images"), tokens.EDITOR_IMAGE_SUFFIXES),
        open_filter(tr("Recordings"), tokens.EDITOR_RECORDING_SUFFIXES),
    )
)

Page = ReviewWindow | PlayerWindow


class Unopenable(Exception):
    """Why a file cannot be opened."""


def is_recording(path: Path) -> bool:
    return path.suffix.lower() in tokens.EDITOR_RECORDING_SUFFIXES


def saved_captures() -> list[Path]:
    """The Recent list, without the files that have gone since."""
    return [path for path in setup_desktop.load_recent_captures() if path.exists()]


def same_file(first: Path | None, second: Path | None) -> bool:
    if first is None or second is None:
        return False
    return first.absolute() == second.absolute()


def open_page(path: Path) -> Page:
    if is_recording(path):
        return PlayerWindow(path)
    reader = QImageReader(str(path))
    image = reader.read()
    if image.isNull():
        raise Unopenable(tr("Snipux cannot open it: {error}", error=reader.errorString()))
    return ReviewWindow(image, saved_path=path)
