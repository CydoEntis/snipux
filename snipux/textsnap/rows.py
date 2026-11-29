"""Which runs of rows are one line of text each."""

from __future__ import annotations

# Rows are lines where they hold ink, with nothing bridged by the stroke's
# width: a terminal leaves two or three blank rows between lines, and on a
# scaled display a stroke-sized bridge crossed them and made a paragraph one
# line. Only a fragment -- the dots over a row of i's, an accent -- joins the
# line beside it: one no taller than this share of that line, and no further
# from it than `FRAGMENT_REACH` of its height.
FRAGMENT_SHARE = 0.4

FRAGMENT_REACH = 0.35

# Lines with no blank row between them at all -- a descender touching the
# ascender below -- are told apart by their x-heights: runs of rows holding
# this share of the busiest row's ink, centres at least `LINE_PITCH` of the
# taller one's height apart. Closer than that is one line whose middle rows
# happen to be light, as the middle of an o is.
CORE_SHARE = 0.35

LINE_PITCH = 1.6


def text_rows(counts: list[int]) -> list[tuple[int, int]]:
    """Runs of rows that are one line of text each, from each row's ink.

    Inked rows first, with no gap bridged; then fragments joined to the line
    beside them; then any run holding several touching lines split between
    their x-heights.
    """
    runs = _inked_runs(counts)
    _join_fragments(runs)

    lines = []
    for top, bottom in runs:
        lines.extend(_split_touching(counts, top, bottom))
    return lines


def _inked_runs(counts: list[int]) -> list[tuple[int, int]]:
    runs = []
    start = None
    for row, count in enumerate(counts):
        if count and start is None:
            start = row
        elif not count and start is not None:
            runs.append((start, row - 1))
            start = None
    if start is not None:
        runs.append((start, len(counts) - 1))
    return runs


def _join_fragments(runs: list[tuple[int, int]]) -> None:
    """Join every fragment to the line beside it, in place."""
    joined = True
    while joined:
        joined = False
        for index in range(len(runs)):
            other = _line_beside(runs, index)
            if other is not None:
                low, high = sorted((index, other))
                runs[low : high + 1] = [(runs[low][0], runs[high][1])]
                joined = True
                break


def _line_beside(runs: list[tuple[int, int]], index: int) -> int | None:
    """The nearer neighbour the run at `index` is a fragment of, or None."""
    top, bottom = runs[index]
    height = bottom - top + 1
    nearest = None
    for other in (index - 1, index + 1):
        if not 0 <= other < len(runs):
            continue
        other_top, other_bottom = runs[other]
        other_height = other_bottom - other_top + 1
        gap = other_top - bottom - 1 if other > index else top - other_bottom - 1
        if height <= FRAGMENT_SHARE * other_height and gap <= max(
            2, round(FRAGMENT_REACH * other_height)
        ):
            if nearest is None or gap < nearest[1]:
                nearest = (other, gap)
    return None if nearest is None else nearest[0]


def _split_touching(counts: list[int], top: int, bottom: int) -> list[tuple[int, int]]:
    """`top`..`bottom` cut into lines between x-heights, or left whole."""
    rows = counts[top : bottom + 1]
    peak = max(rows)
    cores: list[list[int]] = []
    for row, count in enumerate(rows):
        if count < peak * CORE_SHARE:
            continue
        if cores and row - cores[-1][1] <= 2:
            cores[-1][1] = row
        else:
            cores.append([row, row])
    if len(cores) < 2:
        return [(top, bottom)]

    pieces = []
    start = 0
    for (above_top, above_bottom), (below_top, below_bottom) in zip(cores, cores[1:]):
        pitch = (below_top + below_bottom) / 2 - (above_top + above_bottom) / 2
        taller = max(above_bottom - above_top, below_bottom - below_top) + 1
        if pitch < LINE_PITCH * taller or below_top - above_bottom < 2:
            continue
        middle = (above_bottom + below_top) / 2
        cut = min(range(above_bottom + 1, below_top), key=lambda r: (rows[r], abs(r - middle)))
        pieces.append((top + start, top + cut))
        start = cut + 1
    pieces.append((top + start, bottom))
    return pieces
