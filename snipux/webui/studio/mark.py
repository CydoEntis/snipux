"""The page's corner says which scene a frame of it shows, as a colour."""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtGui import QImage

SIZE = QSize(8, 8)
NUMBERS = 4096


def number_on(frame: QImage) -> int:
    """Sixteen steps of each colour, so that no rounding on the way changes
    the number."""
    ratio = frame.devicePixelRatio()
    at = round(3 * ratio)
    if frame.width() <= at or frame.height() <= at:
        return -1
    colour = frame.pixelColor(at, at)
    if colour.alpha() < 255:
        return -1
    red, green, blue = (round(part / 17) for part in colour.getRgb()[:3])
    return red * 256 + green * 16 + blue
