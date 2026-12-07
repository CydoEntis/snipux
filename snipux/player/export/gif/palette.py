"""The 256 colours a frame is reduced to."""

from __future__ import annotations

from array import array
from collections import Counter

from PySide6.QtGui import QImage

from .rows import rows_of

COLOURS = 256

# Red, green, blue, and how many pixels are that.
_Colour = tuple[int, int, int, int]
_Box = list[_Colour]


def palette(image: QImage) -> list[int]:
    """At most 256 colours (0xffRRGGBB) for an RGB32 `image`: its own where
    it has no more than that, and median cut's where it does."""
    pixels: Counter = Counter()
    for row in rows_of(image):
        pixels.update(array("I", row))
    if len(pixels) <= COLOURS:
        return [0xFF000000 | pixel & 0xFFFFFF for pixel in pixels]
    return [_average(box) for box in _median_cut(_merged(pixels))]


def _merged(pixels: Counter) -> _Box:
    """Down to 5 bits a channel, keeping the true average of each: cutting
    tens of thousands of nearly equal colours is what is slow."""
    merged: dict[int, list[int]] = {}
    for pixel, count in pixels.items():
        red, green, blue = pixel >> 16 & 0xFF, pixel >> 8 & 0xFF, pixel & 0xFF
        bucket = merged.setdefault(red >> 3 << 10 | green >> 3 << 5 | blue >> 3, [0, 0, 0, 0])
        bucket[0] += red * count
        bucket[1] += green * count
        bucket[2] += blue * count
        bucket[3] += count
    return [
        (red // count, green // count, blue // count, count)
        for red, green, blue, count in merged.values()
    ]


def _median_cut(colours: _Box) -> list[_Box]:
    boxes = [(_spread(colours), colours)]
    while len(boxes) < COLOURS:
        widest = max(range(len(boxes)), key=lambda index: boxes[index][0][0])
        (gain, axis), box = boxes[widest]
        if gain == 0:
            break
        boxes[widest:widest + 1] = [(_spread(part), part) for part in _halves(box, axis)]
    return [box for _gain, box in boxes]


def _spread(box: _Box) -> tuple[float, int]:
    """How much a box would gain from being cut, and along what."""
    widths = [
        max(colour[axis] for colour in box) - min(colour[axis] for colour in box)
        for axis in range(3)
    ]
    axis = widths.index(max(widths))
    return widths[axis] * sum(colour[3] for colour in box) ** 0.5, axis


def _halves(box: _Box, axis: int) -> tuple[_Box, _Box]:
    """As many pixels in one as in the other, near enough."""
    box.sort(key=lambda colour: colour[axis])
    half = sum(colour[3] for colour in box) / 2
    seen, cut = 0, 1
    for position, colour in enumerate(box[:-1], 1):
        seen += colour[3]
        cut = position
        if seen >= half:
            break
    return box[:cut], box[cut:]


def _average(box: _Box) -> int:
    count = sum(colour[3] for colour in box)
    red, green, blue = (
        sum(colour[axis] * colour[3] for colour in box) // count for axis in range(3)
    )
    return 0xFF000000 | red << 16 | green << 8 | blue
