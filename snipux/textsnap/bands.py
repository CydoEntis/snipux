"""From a sweep to its bands."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRect, QRectF
from PySide6.QtGui import QImage

from .fit import fit_band
from .ink import grey_rows, ink_masks
from .lines import Line, lines_swept
from .spans import drag_direction, dragged_span, swiped_span


def text_bands(image: QImage, stroke: list[QPointF], stroke_width: float) -> list[QRectF]:
    """One band per line of text `stroke` swept, fitted to the words it
    covered, top to bottom -- or no bands when it swept no text.

    `stroke` is the sweep's points and `stroke_width` the width it was
    painted at, both in `image`'s pixels.
    """
    if image.isNull() or len(stroke) < 2 or stroke_width <= 0:
        return []
    points = densified(stroke, max(1.0, stroke_width / 4))

    # The rows the sweep could have meant: its own reach, a pen width more
    # either way. Every column, because a line crossed in passing is taken
    # to its ends, and they can be well outside the sweep.
    region_top = max(0, math.floor(min(p.y() for p in points) - stroke_width))
    region_bottom = min(image.height() - 1, math.ceil(max(p.y() for p in points) + stroke_width))
    if region_bottom < region_top:
        return []
    rows = grey_rows(image, QRect(0, region_top, image.width(), region_bottom - region_top + 1))
    width = image.width()

    half = stroke_width / 2
    left = max(0, math.floor(min(p.x() for p in points) - half))
    right = min(width - 1, math.ceil(max(p.x() for p in points) + half))
    if right < left:
        return []
    masks = ink_masks(rows, left, right)
    if masks is None:
        return []

    lines = lines_swept(masks, left, right, points, region_top, stroke_width)
    return [band.translated(0, region_top) for band in _bands(masks, lines)]


def _bands(masks: list[bytes], lines: list[Line]) -> list[QRectF]:
    """A band for each of `lines`, top to bottom, in the region's rows."""
    by_height = sorted(lines, key=lambda line: line.top)
    downward = drag_direction(lines)

    bands = []
    last = len(by_height) - 1
    for index, line in enumerate(by_height):
        if downward is None:
            span = swiped_span(line)
        else:
            span = dragged_span(line, index == 0, index == last, downward)
        if span is None:
            continue
        bands.append(fit_band(masks, line, *span))
    return bands


def densified(points: list[QPointF], step: float) -> list[QPointF]:
    """`points` with more in between wherever two are further apart than
    `step`, so a fast sweep that skipped a line between two mouse moves still
    has a point on it.
    """
    out = [points[0]]
    for start, end in zip(points, points[1:]):
        distance = math.hypot(end.x() - start.x(), end.y() - start.y())
        steps = max(1, math.ceil(distance / step))
        for i in range(1, steps + 1):
            t = i / steps
            out.append(QPointF(start.x() + (end.x() - start.x()) * t,
                               start.y() + (end.y() - start.y()) * t))
    return out
