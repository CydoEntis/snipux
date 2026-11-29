"""Every offset a frame could have moved by, tried on the coarse copies.

Edges are one bit a cell, so an offset is a shift, an AND and a count of bits:
about ten microseconds for a whole frame, which makes trying all of them
cheaper than being clever about which to try.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import accumulate
from math import sqrt

from . import lanes
from .signature import SAME_STEP, FrameSignature, Grid
from .standing import Bands

# How many of the best offsets are worth a closer look.
_KEPT = 16
# Fewer of the edges than this lining up is chance.
_MIN_SHARE = 0.3
# Edges of one line of text stand or fall together.
_EDGES_PER_WITNESS = 10
# And how far behind the best one they may be.
_WORTH_A_LOOK = 0.25
# Offsets this near each other are the same answer: an edge is matched to
# within a row.
_NEIGHBOURS = 3
# Fewer edges than this say nothing about where a frame is.
_MIN_EDGES = 24

_SAME = lanes.where(lambda step: abs(step) <= SAME_STEP)


def min_overlap(rows: int) -> int:
    """The fewest rows two frames must share to be joined."""
    return max(24, rows // 12)


@dataclass(frozen=True)
class _EdgePlane:
    """One sign of edge in one frame, a bit a cell, and how many of them the
    first n rows hold."""

    bits: int
    totals: list[int]

    @classmethod
    def of(cls, mask: int, grid: Grid) -> "_EdgePlane":
        columns = grid.columns
        bits, digits = lanes.packed(mask, columns * (grid.rows - 1))
        counts = (
            digits.count(b"1", start, start + columns)
            for start in range(0, len(digits), columns)
        )
        return cls(bits, [0, *accumulate(counts)])

    def between(self, first: int, last: int) -> int:
        top = len(self.totals) - 1
        return self.totals[min(last, top)] - self.totals[min(first, top)]


def _changed_cells(earlier: Grid, later: Grid) -> int:
    """0xFF for each cell that changed, or whose neighbour below did, so an
    edge counts unless both of its rows stayed as they were."""
    count = later.count
    gaps = lanes.difference(later.lanes, earlier.lanes, count)
    same = lanes.from_bytes(lanes.to_bytes(gaps, count).translate(_SAME))
    changed = lanes.filled(0xFF, count) & ~same
    return changed | changed >> (8 * later.columns)


def _widened(bits: int, columns: int) -> int:
    """`bits` and the rows either side: a page stopped between two pixels has
    its edges on either of them."""
    return bits | bits << columns | bits >> columns


class OffsetSearch:
    """The offsets `later` may have moved by since `earlier`, best first."""

    def __init__(self, earlier: FrameSignature, later: FrameSignature, bands: Bands):
        self._rows = later.rows
        self._columns = later.coarse.columns
        self._bands = bands
        changed = _changed_cells(earlier.coarse, later.coarse)
        between = lanes.rows_between(
            bands.header, self._rows - bands.footer, self._columns
        )
        self._moved = [
            _EdgePlane.of(mask & changed & between, later.coarse)
            for mask in later.coarse.edges
        ]
        count = self._columns * (self._rows - 1)
        self._exact = [
            lanes.packed(mask & between, count)[0] for mask in earlier.coarse.edges
        ]
        self._widened = [_widened(edges, self._columns) for edges in self._exact]

    def best(self) -> list[int]:
        """Up to `_KEPT` offsets worth a closer look, the likeliest first."""
        chosen: list[int] = []
        scored = sorted(self._scored(), reverse=True)
        for score, offset in scored:
            if len(chosen) == _KEPT or score < scored[0][0] - _WORTH_A_LOOK:
                break
            if all(abs(offset - other) > _NEIGHBOURS for other in chosen):
                chosen.append(offset)
        return [self._sharpened(offset) for offset in chosen]

    def _scored(self) -> list[tuple[float, int]]:
        standing = self._bands.header + self._bands.footer
        reach = self._rows - standing - min_overlap(self._rows)
        scored = []
        for offset in range(-reach, reach + 1):
            score = self._score(offset) if offset else None
            if score is not None:
                scored.append((score, offset))
        return scored

    def _score(self, offset: int) -> float | None:
        """The share of edges that line up, less what it might be off by with
        this few of them; None where most do not or there are too few."""
        # A row more either way, as `_widened` may find an edge there.
        first = max(max(-offset, 0) + self._bands.header - 1, 0)
        last = self._rows - max(offset, 0) - self._bands.footer + 1
        looked_at = sum(plane.between(first, last) for plane in self._moved)
        if looked_at < _MIN_EDGES:
            return None
        share = self._hits(self._widened, offset) / looked_at
        if share < _MIN_SHARE:
            return None
        return share - 1 / sqrt(looked_at / _EDGES_PER_WITNESS)

    def _hits(self, edges: list[int], offset: int) -> int:
        shift = offset * self._columns
        return sum(
            (plane.bits & lanes.shifted(each, shift)).bit_count()
            for plane, each in zip(self._moved, edges)
        )

    def _sharpened(self, offset: int) -> int:
        """`offset` or the row beside it that lines edges up exactly, which
        `_widened` cannot tell apart."""
        near = range(offset - 2, offset + 3)
        return max(near, key=lambda each: self._hits(self._exact, each))
