"""A band sized from the type rather than the letters."""

from __future__ import annotations

from PySide6.QtCore import QRectF

from .lines import Line

# A band reaches this far above the line's x-height and below its baseline,
# in x-heights, so that lines with and without ascenders and descenders get
# the same band -- the height of the type, not of the letters that happen to
# be in it.
ASCENT = 0.6

DESCENT = 0.45

# Rows holding this share of the busiest row's ink are the x-height.
X_HEIGHT_SHARE = 0.4


def fit_band(masks: list[bytes], line: Line, start: int, end: int) -> QRectF:
    """The band over columns `start`..`end` of `line`, in the region's rows.

    Sized from the type rather than the letters: the x-height is found from
    the rows busiest with ink, and the band reaches `ASCENT` above it and
    `DESCENT` below, and never less than the ink itself.
    """
    counts = [mask[start : end + 1].count(1) for mask in masks[line.top : line.bottom + 1]]
    inked = [row for row, count in enumerate(counts) if count]
    ink_top, ink_bottom = inked[0], inked[-1]
    busiest = max(counts)
    core = [row for row, count in enumerate(counts) if count >= busiest * X_HEIGHT_SHARE]
    x_height = core[-1] - core[0] + 1
    top = min(ink_top, core[0] - ASCENT * x_height)
    bottom = max(ink_bottom + 1, core[-1] + 1 + DESCENT * x_height)
    pad = max(1.0, round((bottom - top) * 0.08))
    # Kept inside the line's own slot: on tightly set text -- a terminal, a
    # dense editor -- the type is taller than the pitch, and two swept lines
    # would otherwise be highlighted by two overlapping bands.
    first_row = max(line.top + top - pad, line.slot_top)
    last_row = min(line.top + bottom + pad, line.slot_bottom)
    return QRectF(start - pad, first_row, end - start + 1 + 2 * pad, last_row - first_row)
