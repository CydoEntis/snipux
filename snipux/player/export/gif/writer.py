"""A GIF file, as bytes."""

from __future__ import annotations

import struct
from typing import BinaryIO

from PySide6.QtCore import QRect
from PySide6.QtGui import QImage

from .lzw import lzw
from .palette import COLOURS, palette
from .rows import changed_rect, rows_of

# Delays are whole hundredths of a second, and a 16-bit count of them.
_MAX_DELAY = 0xFFFF


class GifWriter:
    """Writes a looping GIF to `out`. Times are seconds from its start.

    No widgets, no threads: fed pictures in order, it writes as it goes, on
    whatever thread its caller runs it.
    """

    def __init__(self, out: BinaryIO, width: int, height: int):
        self._out = out
        self._size = (width, height)
        # What is on screen, at the precision a change has to show at to
        # count: 5 or 6 bits a channel, which is below what a codec's noise
        # reaches. Without it every frame of a still picture is all new.
        self._shown: list[bytes] | None = None
        # Not written yet: how long it is shown is only known from the next.
        self._held: tuple[QImage, QRect, float] | None = None
        # How many hundredths have been written. Every delay is measured
        # against this, so rounding one never moves the ones after it.
        self._written = 0
        out.write(b"GIF89a" + struct.pack("<HHBBB", width, height, 0x70, 0, 0))
        out.write(b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00")

    def add(self, image: QImage, time: float) -> None:
        """Show `image`, which must be the writer's size, from `time` on."""
        image = image.convertToFormat(QImage.Format.Format_RGB32)
        rows = rows_of(image.convertToFormat(QImage.Format.Format_RGB16))
        if self._shown is None:
            area = QRect(0, 0, *self._size)
        else:
            area = changed_rect(self._shown, rows, 2)
            if area.isEmpty():
                return
        self._shown = rows
        self._flush(time)
        self._held = (image.copy(area), area, time)

    def finish(self, end: float) -> None:
        """Write what is left, shown until `end`."""
        self._flush(end)
        self._out.write(b"\x3b")

    def _flush(self, until: float) -> None:
        if self._held is None:
            return
        image, area, _since = self._held
        self._held = None
        due = round(until * 100)
        # Two is the least that players honour; less is played at ten.
        delay = min(max(2, due - self._written), _MAX_DELAY)
        self._written += delay
        self._write_frame(image, area, delay)

    def _write_frame(self, image: QImage, area: QRect, delay: int) -> None:
        table = palette(image)
        indexed = image.convertToFormat(QImage.Format.Format_Indexed8, table)
        # Left in place when the next one is drawn over it.
        self._out.write(b"\x21\xf9\x04" + struct.pack("<BHB", 0x04, delay, 0) + b"\0")
        self._out.write(
            b"\x2c"
            + struct.pack("<HHHHB", area.x(), area.y(), area.width(), area.height(), 0x87)
            + _colour_table(table)
            + b"\x08"
        )
        data = lzw(b"".join(rows_of(indexed)))
        for start in range(0, len(data), 255):
            block = data[start:start + 255]
            self._out.write(bytes((len(block),)) + block)
        self._out.write(b"\0")


def _colour_table(table: list[int]) -> bytes:
    return b"".join(
        struct.pack("BBB", colour >> 16 & 0xFF, colour >> 8 & 0xFF, colour & 0xFF)
        for colour in table
    ).ljust(3 * COLOURS, b"\0")
