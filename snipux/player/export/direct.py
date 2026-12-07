"""The exports that need no encoder: the recording as it is, and one frame
of it."""

from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtGui import QImage


def export_copy(source: Path, destination: Path) -> str:
    """The untrimmed WebM path: what was recorded, byte for byte.

    `copy2` rather than a re-encode because there is nothing to change --
    re-encoding an untrimmed recording would cost time and a generation of
    quality to produce the same clip.
    """
    shutil.copy2(source, destination)
    return str(destination)


def export_frame(image: QImage, destination: Path) -> str:
    """"Current frame as PNG" -- how a still gets out without leaving the window."""
    if image is None or image.isNull():
        raise ValueError("no frame under the playhead")
    if not image.save(str(destination), "PNG"):
        raise OSError(f"could not write {destination}")
    return str(destination)
