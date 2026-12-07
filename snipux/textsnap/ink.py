"""The pixels of an image as ink on a flat background."""

from __future__ import annotations

from PySide6.QtCore import QRect
from PySide6.QtGui import QImage

# Grey levels between a pixel and the background for it to count as ink.
# Low enough for the anti-aliased body of small text and for grey-on-grey
# code comments; high enough that a panel a shade off the background, or
# JPEG noise, is not a line of text.
INK_CONTRAST = 56

# The share of the pixels under a sweep the background must hold -- within a
# few grey levels -- for there to be a background at all. A photo spreads
# its pixels over many greys and never reaches it.
FLAT_BACKGROUND_SHARE = 0.40

BACKGROUND_TOLERANCE = 6


def ink_masks(rows: list[bytes], left: int, right: int) -> list[bytes] | None:
    """`rows` with 1 for ink and 0 for background, or None when there is no
    flat background between columns `left` and `right`."""
    background = flat_background(b"".join(row[left : right + 1] for row in rows))
    if background is None:
        return None
    is_ink = bytes(1 if abs(grey - background) >= INK_CONTRAST else 0 for grey in range(256))
    return [row.translate(is_ink) for row in rows]


def grey_rows(image: QImage, rect: QRect) -> list[bytes]:
    """`rect` of `image` as one bytes of greys per row, `rect`'s own width.

    Through `bytes` rather than a pixel at a time: `translate`, `count` and
    `find` then do the per-pixel work in C, which is what keeps a 4K frame
    under a moment on release with no numerical library.
    """
    grey = image.copy(rect).convertToFormat(QImage.Format.Format_Grayscale8)
    stride = grey.bytesPerLine()
    bits = grey.constBits()
    bits = bits[:grey.sizeInBytes()]
    data = bytes(bits)
    width = grey.width()
    return [data[row * stride : row * stride + width] for row in range(grey.height())]


def flat_background(sample: bytes) -> int | None:
    """The grey most of `sample` is, or None when no one grey is most of it."""
    if not sample:
        return None
    counts = [sample.count(grey) for grey in range(256)]
    mode = max(range(256), key=counts.__getitem__)
    near = sum(counts[max(0, mode - BACKGROUND_TOLERANCE) : mode + BACKGROUND_TOLERANCE + 1])
    return mode if near >= FLAT_BACKGROUND_SHARE * len(sample) else None


def columns(masks: list[bytes]) -> bytes:
    """1 for every column any of `masks` has ink in.

    Each mask is all 0 and 1 bytes, so or-ing them as big integers ors every
    column at once and cannot carry into the next.
    """
    combined = 0
    for mask in masks:
        combined |= int.from_bytes(mask, "big")
    return combined.to_bytes(len(masks[0]), "big")
