"""The lines of text a sweep's points fall on."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF

from .ink import columns
from .rows import text_rows

# A line the sweep only brushed -- fewer than this share of the points of the
# line it spent longest on -- is the hand wandering, not a line meant.
BRUSHED_SHARE = 0.25


@dataclass
class Line:
    """One run of inked rows the sweep reached, in the region's rows."""

    top: int
    bottom: int
    columns: bytes  # 1 where any row of the line has ink, across the image
    reach: list[float]  # the x of every sweep point that fell on this line, in order
    first_point: int  # index of the first sweep point on this line
    # Halfway to the line above and to the line below, in the region's rows:
    # the rows this line may have. A band is the height of the type, which on
    # tightly set text is taller than the line pitch, so without this the
    # bands of two swept lines would overlap each other.
    slot_top: float
    slot_bottom: float

    @property
    def height(self) -> int:
        return self.bottom - self.top + 1


def lines_swept(
    masks: list[bytes],
    left: int,
    right: int,
    points: list[QPointF],
    region_top: int,
    stroke_width: float,
) -> list[Line]:
    """The lines of text in `masks` that the sweep's points fall on.

    Rows are lines by the ink between `left` and `right`, the sweep's own
    columns: `text_rows` finds them. A run too short to be type, or too tall
    to be one line of it, is not a line. Each point goes to the nearest line
    within a quarter of a line height, so a sweep riding between two lines
    lands on one of them rather than both, and a line only brushed is dropped.
    """
    counts = [mask[left : right + 1].count(1) for mask in masks]
    tallest = max(stroke_width * 4, 64.0)
    runs = [(top, bottom) for top, bottom in text_rows(counts) if 3 <= bottom - top + 1 <= tallest]
    if not runs:
        return []

    reach, first = _reached(runs, points, region_top)
    if not reach:
        return []

    longest = max(len(xs) for xs in reach.values())
    lines = []
    for run_index, xs in reach.items():
        if len(xs) < max(2, BRUSHED_SHARE * longest):
            continue
        lines.append(_line(masks, runs, run_index, xs, first[run_index]))
    return lines


def _reached(
    runs: list[tuple[int, int]], points: list[QPointF], region_top: int
) -> tuple[dict[int, list[float]], dict[int, int]]:
    """For each run a point fell on, by its index: the x of every such
    point in order, and the index of the first."""
    reach: dict[int, list[float]] = {}
    first: dict[int, int] = {}
    for index, point in enumerate(points):
        nearest = _nearest(runs, point.y() - region_top)
        if nearest is not None:
            reach.setdefault(nearest, []).append(point.x())
            first.setdefault(nearest, index)
    return reach, first


def _nearest(runs: list[tuple[int, int]], y: float) -> int | None:
    best, best_distance = None, None
    for run_index, (top, bottom) in enumerate(runs):
        distance = max(top - y, y - bottom, 0.0)
        if distance <= (bottom - top + 1) * 0.25 and (
            best_distance is None or distance < best_distance
        ):
            best, best_distance = run_index, distance
    return best


def _line(
    masks: list[bytes],
    runs: list[tuple[int, int]],
    run_index: int,
    xs: list[float],
    first_point: int,
) -> Line:
    top, bottom = runs[run_index]
    above = runs[run_index - 1][1] if run_index else None
    below = runs[run_index + 1][0] if run_index + 1 < len(runs) else None
    return Line(
        top,
        bottom,
        columns(masks[top : bottom + 1]),
        xs,
        first_point,
        slot_top=(above + top) / 2 if above is not None else float("-inf"),
        slot_bottom=(bottom + below) / 2 if below is not None else float("inf"),
    )
