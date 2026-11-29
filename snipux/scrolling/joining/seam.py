"""Where to cut from one frame to the next.

A cut lies inside the rows both frames hold, clear of what stays put at the
top and bottom of the window, and where the two frames agree. Because every
frame but the first and last is cut on both sides, whatever sits at the edges
-- a sticky header, a footer, a floating button -- is taken only from the
first frame and the last, whether or not it was recognised.
"""

from __future__ import annotations

from itertools import accumulate

from .agreement import Overlap
from .signature import FrameSignature
from .standing import left_behind, recognised_bands

# Rows left between a band and a cut, for the shadow a header casts.
_PAD = 4
# Rows either side of the cut that must agree, and how far they may not.
_MARGIN = 12
_MAX_WRONG = 0.35
# What a cut as far as possible from the middle costs against one at it.
_OFF_CENTRE = 0.05

def find_seam(
    earlier: FrameSignature,
    later: FrameSignature,
    offset: int,
    not_before: int = 0,
) -> int | None:
    """The first row of `later` to use, in its own rows, when it sits `offset`
    rows further down the page than `earlier`; None where no row will do.

    `not_before` is the row of `earlier` its own strip starts at.
    """
    fixed = left_behind(earlier, later, offset)
    bands = recognised_bands(fixed, later)
    first = max(bands.header + _PAD, not_before - offset)
    last = later.rows - offset - bands.footer - _PAD
    if last - first < _MARGIN:
        return None
    wrong = Overlap(earlier, later, offset, fixed).wrong_shares()
    return _best_row(wrong, first, last)


def _best_row(wrong: list[float], first: int, last: int) -> int | None:
    totals = [0.0, *accumulate(wrong)]
    centre, half = (first + last) / 2, max((last - first) / 2, 1)
    best, best_cost = None, _MAX_WRONG
    for row in range(first, last + 1):
        above, below = max(row - _MARGIN, 0), min(row + _MARGIN, len(wrong))
        share = (totals[below] - totals[above]) / max(below - above, 1)
        cost = share + _OFF_CENTRE * abs(row - centre) / half
        if share <= _MAX_WRONG and cost < best_cost:
            best, best_cost = row, cost
    return best
