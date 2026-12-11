"""Which frames of a recording are read, and what each one says.

A frame is looked at every quarter of a second, and few of them are read.
Reading is what costs -- a second or so per frame with tesseract, about
half that with Windows OCR -- and a screen recording is mostly the same
picture over and over:

- a frame **the same as the last one read** is known without reading it:
  the same pixels hold the same words. A still screen costs one read.
- a frame that has **changed a little** (a caret blinking, a word typed)
  is read once a second while it goes on changing. One not read in
  between is *unknown*, and `spans` stretches a span across it rather than
  trusting the last read for it.
- a frame that has **changed a lot** (a page scrolled, another window) is
  read at once, for that is where something new appears all at once.

A quarter of a second is how late a change can be noticed, and so how
much a span may need to be stretched; finer would decode four times the
frames to save less than a frame's worth of a black box.

Runs on the scan's worker thread, one frame after another, and touches no
widget.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QImage

LOOK_EVERY_S = 0.25
READ_EVERY_S = 1.0

# What a frame is compared by: small enough to compare in a millisecond,
# and averaged down from the whole frame, so a single word typed still
# moves a cell or two.
_SIGNATURE = QSize(96, 54)
# A cell this many grey levels off has changed. Under it is what a codec's
# noise does to a still screen.
_CHANGED_LEVELS = 6
# This share of the cells changed is a new picture.
_NEW_PICTURE = 0.10


@dataclass(frozen=True)
class Sample:
    """One frame looked at: `at` seconds into the source, and `places` to
    cover on it in the video's own pixels -- or None where it changed since
    the last read and was not read itself."""

    at: float
    places: tuple[QRectF, ...] | None


def signature(image: QImage) -> bytes:
    """`image` as a few thousand grey levels."""
    small = image.scaled(
        _SIGNATURE,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    ).convertToFormat(QImage.Format.Format_Grayscale8)
    width = small.width()
    # Row by row: a scan line's padding is not part of the picture.
    return b"".join(
        small.constScanLine(row)[:width].tobytes() for row in range(small.height())
    )


def changed_share(before: bytes, after: bytes) -> float:
    if len(before) != len(after) or not before:
        return 1.0
    changed = sum(1 for was, now in zip(before, after) if abs(was - now) > _CHANGED_LEVELS)
    return changed / len(before)


class Sampler:
    """Reads, or knows, or does not know, each frame it is given in turn.

    `read` turns a frame into the places on it to cover, and raises if it
    cannot read it.
    """

    def __init__(self, read: Callable[[QImage], list[QRectF]]):
        self._read = read
        self._read_at = 0.0
        self._read_signature: bytes | None = None
        self._read_places: tuple[QRectF, ...] = ()

    def take(self, at: float, image: QImage) -> Sample:
        seen = signature(image)
        if self._read_signature is not None:
            share = changed_share(self._read_signature, seen)
            if share == 0:
                return Sample(at, self._read_places)
            if share < _NEW_PICTURE and at - self._read_at < READ_EVERY_S:
                return Sample(at, None)
        places = tuple(self._read(image))
        self._read_at, self._read_signature, self._read_places = at, seen, places
        return Sample(at, places)
