"""From a mark's corners to whole pixels of the image it obscures or crops."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRect, QRectF

from .base import rect_from_corners


def rounded_pixel_rect(rect: QRectF) -> QRect:
    """Round a normalized QRectF to a QRect the way Frame.crop() does
    (capture.py): both edges rounded independently and width/height taken
    as their difference, not width rounded on its own. Keeps crop/blur/
    pixelate consistent with each other under fractional coordinates, for
    the same tiling reason Frame.crop()'s docstring gives.
    """
    left = round(rect.left())
    top = round(rect.top())
    right = round(rect.right())
    bottom = round(rect.bottom())
    return QRect(left, top, right - left, bottom - top)


def clamped_pixel_rect(start: QPointF, end: QPointF, bounds: QRect) -> QRect | None:
    """The image-pixel rect an obscuring shape should sample/replace, or
    None if there's nothing to do. `bounds` is the image's own rect.

    None covers two cases: a degenerate rect (start == end, or any zero
    width/height), which happens on every paintEvent of a fresh in-progress
    drag before the user has moved the mouse; and a rect that rounds past
    the image's own bounds, which QImage.copy() would otherwise pad with
    undefined pixels rather than raise on — a silent-corruption risk, not
    just an edge case, so it's clamped here rather than left to the caller.
    """
    rect = rect_from_corners(start, end)
    if rect.width() <= 0 or rect.height() <= 0:
        return None
    pixel_rect = rounded_pixel_rect(rect).intersected(bounds)
    if pixel_rect.width() <= 0 or pixel_rect.height() <= 0:
        return None
    return pixel_rect
