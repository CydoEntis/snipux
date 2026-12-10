"""Which files `snipux PATH` can open, and in what."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QImageReader

from snipux import design


def editor_for(path: Path) -> str:
    """Which editor opens `path`: "video" for a recording, "image" for
    anything else -- `QImageReader` is what then decides whether it really
    is one.
    """
    if path.suffix.lower() in design.tokens.EDITOR_RECORDING_SUFFIXES:
        return "video"
    return "image"


def unopenable_reason(path: Path) -> str | None:
    """Why `snipux PATH` cannot open `path`, or None when it can.

    Asked in the launching process, before anything is forwarded, so a
    typo in a terminal is answered in that terminal rather than as a
    balloon from a resident the user may not know is running.
    """
    if not path.is_file():
        return f"{path} does not exist."
    if editor_for(path) == "video" or QImageReader(str(path)).canRead():
        return None
    return f"{path.name} is not an image or a recording Snipux can open."
