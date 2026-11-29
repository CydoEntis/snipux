"""A GIF encoder, for where there is no system ffmpeg.

Neither Qt nor the FFmpeg it bundles can write one, and a dependency for it
is not worth having: the format is small, and the two things that would be
slow in Python -- reducing a picture to 256 colours and finding what changed
-- are done by Qt and by comparing bytes.

Not as good as ffmpeg's: no dithering, so a gradient shows bands. Screen
recordings are mostly flat colour, which comes out exact.

No widgets, no threads: `GifWriter` is fed pictures in order and writes as it
goes, on whatever thread its caller runs it.
"""

from __future__ import annotations

import struct
from array import array
from collections import Counter
from typing import BinaryIO

from PyQt6.QtCore import QRect
from PyQt6.QtGui import QImage

_COLOURS = 256
# Delays are whole hundredths of a second, and a 16-bit count of them.
_MAX_DELAY = 0xFFFF


def lzw(indexes: bytes) -> bytes:
    """`indexes` -- one byte each, all 256 in use -- as GIF's LZW code
    stream. Measured at 20-70 ms for 640x360."""
    clear = _COLOURS
    end = clear + 1
    size = 9
    out = bytearray()
    bits, held = clear, size
    table: dict[int, int] = {}
    get = table.get
    following = end + 1
    limit = 1 << size
    prefix = indexes[0]
    for index in memoryview(indexes)[1:]:
        key = prefix << 8 | index
        code = get(key)
        if code is not None:
            prefix = code
            continue
        bits |= prefix << held
        held += size
        while held >= 8:
            out.append(bits & 0xFF)
            bits >>= 8
            held -= 8
        if following < 4096:
            table[key] = following
            if following == limit:
                size += 1
                limit <<= 1
            following += 1
        else:
            bits |= clear << held
            held += size
            table.clear()
            following = end + 1
            size = 9
            limit = 1 << size
        prefix = index
    bits |= prefix << held
    held += size
    # What a decoder has learned by now can be one code ahead of `size`.
    while held >= 8:
        out.append(bits & 0xFF)
        bits >>= 8
        held -= 8
    if following == limit and size < 12:
        size += 1
    bits |= end << held
    held += size
    while held > 0:
        out.append(bits & 0xFF)
        bits >>= 8
        held -= 8
    return bytes(out)


def _rows(image: QImage) -> list[bytes]:
    """Each row's pixels, without the padding Qt ends a row with."""
    width = image.width() * image.depth() // 8
    return [image.constScanLine(y).asstring(width) for y in range(image.height())]


def changed_rect(before: list[bytes], after: list[bytes], pixel_bytes: int) -> QRect:
    """The smallest rectangle holding every pixel that differs. Empty when
    none does."""
    differing = [y for y, (old, new) in enumerate(zip(before, after)) if old != new]
    if not differing:
        return QRect()
    width = len(after[0]) // pixel_bytes
    left, right = width, 0
    for y in differing:
        old, new = before[y], after[y]
        # How much of the row's start is the same, then of its end, by
        # halving: comparing a slice is one memcmp.
        low, high = 0, left
        while low < high:
            middle = (low + high + 1) // 2
            cut = middle * pixel_bytes
            if old[:cut] == new[:cut]:
                low = middle
            else:
                high = middle - 1
        left = min(left, low)
        low, high = right, width
        while low < high:
            middle = (low + high) // 2
            cut = middle * pixel_bytes
            if old[cut:] == new[cut:]:
                high = middle
            else:
                low = middle + 1
        right = max(right, low)
    return QRect(left, differing[0], right - left, differing[-1] - differing[0] + 1)


def palette(image: QImage) -> list[int]:
    """At most 256 colours (0xffRRGGBB) for an RGB32 `image`: its own where
    it has no more than that, and median cut's where it does."""
    pixels: Counter = Counter()
    for row in _rows(image):
        pixels.update(array("I", row))
    if len(pixels) <= _COLOURS:
        return [0xFF000000 | pixel & 0xFFFFFF for pixel in pixels]

    # Merged to 5 bits a channel first, keeping the true average of each:
    # cutting tens of thousands of nearly equal colours is what is slow.
    merged: dict[int, list[int]] = {}
    for pixel, count in pixels.items():
        red, green, blue = pixel >> 16 & 0xFF, pixel >> 8 & 0xFF, pixel & 0xFF
        bucket = merged.setdefault(red >> 3 << 10 | green >> 3 << 5 | blue >> 3, [0, 0, 0, 0])
        bucket[0] += red * count
        bucket[1] += green * count
        bucket[2] += blue * count
        bucket[3] += count
    colours = [
        (red // count, green // count, blue // count, count)
        for red, green, blue, count in merged.values()
    ]

    def spread(box):
        """How much a box would gain from being cut, and along what."""
        widths = [
            max(colour[axis] for colour in box) - min(colour[axis] for colour in box)
            for axis in range(3)
        ]
        axis = widths.index(max(widths))
        return widths[axis] * sum(colour[3] for colour in box) ** 0.5, axis

    boxes = [(spread(colours), colours)]
    while len(boxes) < _COLOURS:
        widest = max(range(len(boxes)), key=lambda index: boxes[index][0][0])
        (gain, axis), box = boxes[widest]
        if gain == 0:
            break
        box.sort(key=lambda colour: colour[axis])
        half = sum(colour[3] for colour in box) / 2
        seen, cut = 0, 1
        for position, colour in enumerate(box[:-1], 1):
            seen += colour[3]
            cut = position
            if seen >= half:
                break
        boxes[widest:widest + 1] = [
            (spread(part), part) for part in (box[:cut], box[cut:])
        ]

    table = []
    for _gain, box in boxes:
        count = sum(colour[3] for colour in box)
        red, green, blue = (
            sum(colour[axis] * colour[3] for colour in box) // count for axis in range(3)
        )
        table.append(0xFF000000 | red << 16 | green << 8 | blue)
    return table


class GifWriter:
    """Writes a looping GIF to `out`. Times are seconds from its start."""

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
        rows = _rows(image.convertToFormat(QImage.Format.Format_RGB16))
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

        table = palette(image)
        indexed = image.convertToFormat(QImage.Format.Format_Indexed8, table)
        colours = b"".join(
            struct.pack("BBB", colour >> 16 & 0xFF, colour >> 8 & 0xFF, colour & 0xFF)
            for colour in table
        ).ljust(3 * _COLOURS, b"\0")
        data = lzw(b"".join(_rows(indexed)))
        # Left in place when the next one is drawn over it.
        self._out.write(b"\x21\xf9\x04" + struct.pack("<BHB", 0x04, delay, 0) + b"\0")
        self._out.write(
            b"\x2c"
            + struct.pack("<HHHHB", area.x(), area.y(), area.width(), area.height(), 0x87)
            + colours
            + b"\x08"
        )
        for start in range(0, len(data), 255):
            block = data[start:start + 255]
            self._out.write(bytes((len(block),)) + block)
        self._out.write(b"\0")
