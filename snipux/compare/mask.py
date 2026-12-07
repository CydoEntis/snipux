"""Which pixels of two pictures differ by more than noise does.

Qt does the per-pixel work, so no Python loop ever visits a pixel: a painter
in Difference mode leaves |older - newer| in every channel, and
`bytes.translate` turns each channel into 0 or 1 at C speed.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRect, QSize
from PySide6.QtGui import QImage, QPainter

# A channel has to move by more than this, of 255, for its pixel to count as
# changed. Lossless screenshots of the same screen match exactly, so what
# moves less than an eighth of the way is what nobody would call a change:
# a gradient dithered again, a shadow or a font's fringe smoothed a little
# differently, the colour wobble of a picture that went through JPEG. A
# change anyone would point at -- new text, a moved icon, another colour --
# moves its channels far further than this.
TOLERANCE = 32

_SIGNIFICANT = bytes(0 if value <= TOLERANCE else 1 for value in range(256))
_RGB = 3


@dataclass(frozen=True)
class Mask:
    """Three bytes a pixel, red, green and blue, each nonzero where that
    channel changed. In the pixels of the pictures, from their top left."""

    data: bytes
    width: int
    height: int
    stride: int

    def row(self, y: int, left: int = 0, right: int | None = None) -> bytes:
        """Of pixel row `y`, the pixels from `left` up to `right`."""
        start = y * self.stride
        right = self.width if right is None else right
        return self.data[start + left * _RGB : start + right * _RGB]


def overlap(older: QImage, newer: QImage) -> QSize:
    """What both have, from the top left. In image pixels."""
    return QSize(
        min(older.width(), newer.width()), min(older.height(), newer.height())
    )


def changed_pixels(older: QImage, newer: QImage) -> Mask:
    size = overlap(older, newer)
    difference = _top_left(older, size)
    painter = QPainter(difference)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Difference)
    painter.drawImage(0, 0, _top_left(newer, size))
    painter.end()
    # Without its alpha: an opaque one differs from itself as 255.
    rgb = difference.convertToFormat(QImage.Format.Format_RGB888)
    bits = rgb.constBits()
    bits = bits[:rgb.sizeInBytes()]
    data = bytes(bits).translate(_SIGNIFICANT)
    return Mask(data, rgb.width(), rgb.height(), rgb.bytesPerLine())


def _top_left(image: QImage, size: QSize) -> QImage:
    """A copy of its own, in image pixels: a picture of a scaled screen would
    otherwise be drawn at its logical size, which is not the size compared."""
    image = image.convertToFormat(QImage.Format.Format_RGB32)
    image = image.copy(QRect(0, 0, size.width(), size.height()))
    image.setDevicePixelRatio(1.0)
    return image
