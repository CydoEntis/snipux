"""From a picture to what the codes in it say."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from .codewords import data_in
from .finder import find_corners
from .grid import read_modules
from .message import Unreadable, message_in
from .pixels import Pixels, thresholds

# A code is readable at far fewer pixels than a whole monitor has.
_MOST = 2000


def read_all(image: QImage) -> list[str]:
    """What each QR code in `image` says, as they are come to."""
    if image.width() > _MOST or image.height() > _MOST:
        image = image.scaled(
            _MOST, _MOST, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    grey = image.convertToFormat(QImage.Format.Format_Grayscale8)
    for threshold, inverted in thresholds(grey):
        found = _read(Pixels(grey, threshold, inverted))
        if found:
            return found
    return []


def _read(pixels: Pixels) -> list[str]:
    found = []
    for corners in find_corners(pixels):
        try:
            said = message_in(*data_in(read_modules(pixels, corners)))
        except Unreadable:
            # Three corners that were not one code's.
            continue
        if said and said not in found:
            found.append(said)
    return found
