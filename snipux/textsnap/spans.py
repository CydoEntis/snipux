"""Which columns of each line a sweep meant, one swipe at a time or a drag."""

from __future__ import annotations

import math

from .lines import Line

# A gap between two inked columns up to this many line heights is inside a
# word; wider is the space between words. Proportional fonts put a word
# space near a quarter of the line height, letters well under a tenth.
WORD_GAP = 0.18

# Up to this many line heights is still the same line of text. Wider is a
# column gutter, or the edge of the text.
LINE_GAP = 1.2

# How far, in line heights, one line's stretch of a drag selection may reach
# back over the line before's and still carry on from it.
DRAG_OVERLAP = 1.5


def drag_direction(lines: list[Line]) -> bool | None:
    """True for a drag selection made top down, False for one made bottom
    up, None for anything else -- one line, or a swipe per line.

    A drag enters its lines in order of height, and its stretch on each line
    carries on from the one before: all left to right, or all right to left,
    never doubling back over more than `DRAG_OVERLAP` line heights of it. A
    swipe per line goes back over the same columns on every line.
    """
    if len(lines) < 2:
        return None
    by_order = sorted(lines, key=lambda line: line.first_point)
    by_height = sorted(lines, key=lambda line: line.top)
    if by_order == by_height:
        downward = True
    elif by_order == by_height[::-1]:
        downward = False
    else:
        return None
    steps = list(zip(by_order, by_order[1:]))
    for rightward in (True, False):
        if all(
            _carries_on(before, after, rightward) for before, after in steps
        ):
            return downward
    return None


def _carries_on(before: Line, after: Line, rightward: bool) -> bool:
    slack = DRAG_OVERLAP * max(before.height, after.height)
    if rightward:
        return min(after.reach) >= max(before.reach) - slack
    return max(after.reach) <= min(before.reach) + slack


def swiped_span(line: Line) -> tuple[int, int] | None:
    """The words a swipe along `line` covered, or None if it covered no ink."""
    columns = line.columns
    word_gap = _word_gap(line)
    reach_left = max(0, math.floor(min(line.reach)))
    reach_right = min(len(columns) - 1, math.ceil(max(line.reach)))
    start = columns.find(1, reach_left, reach_right + 1)
    if start == -1:
        return None
    end = columns.rfind(1, reach_left, reach_right + 1)
    return _run_start(columns, start, word_gap), _run_end(columns, end, word_gap)


def dragged_span(
    line: Line, top: bool, bottom: bool, downward: bool
) -> tuple[int, int] | None:
    """`line`'s part of a drag selection, or None if there is no ink on it.

    Where the drag is on the top and bottom lines is where it began or ended
    there: the top line's first point on a drag made top down, its last on
    one made bottom up, and the other way round for the bottom line.
    """
    columns = line.columns
    word_gap = _word_gap(line)
    line_gap = _line_gap(line)
    if top:
        at = line.reach[0] if downward else line.reach[-1]
        start = _word_from(columns, round(at), word_gap)
        if start is None:
            return None
        return start, _run_end(columns, start, line_gap)
    if bottom:
        at = line.reach[-1] if downward else line.reach[0]
        end = _word_to(columns, round(at), word_gap)
        if end is None:
            return None
        return _run_start(columns, end, line_gap), end
    inside = columns.find(1, max(0, math.floor(min(line.reach))),
                          min(len(columns), math.ceil(max(line.reach)) + 1))
    if inside == -1:
        return None
    return _run_start(columns, inside, line_gap), _run_end(columns, inside, line_gap)


def _word_gap(line: Line) -> int:
    return max(1, round(line.height * WORD_GAP))


def _line_gap(line: Line) -> int:
    return max(_word_gap(line) + 1, round(line.height * LINE_GAP))


def _word_from(columns: bytes, at: int, gap: int) -> int | None:
    """The start of the word at column `at`, or of the next one when `at` is
    in the space before it. None when nothing follows on the line.
    """
    at = min(max(at, 0), len(columns) - 1)
    behind = columns.rfind(1, 0, at + 1)
    if behind != -1 and at - behind <= gap:
        return _run_start(columns, behind, gap)
    ahead = columns.find(1, at)
    return None if ahead == -1 else ahead


def _word_to(columns: bytes, at: int, gap: int) -> int | None:
    """The end of the word at column `at`, or of the one before when `at` is
    in the space after it. None when nothing comes before it on the line.
    """
    at = min(max(at, 0), len(columns) - 1)
    ahead = columns.find(1, at)
    if ahead != -1 and ahead - at <= gap:
        return _run_end(columns, ahead, gap)
    behind = columns.rfind(1, 0, at + 1)
    return None if behind == -1 else _run_end(columns, behind, gap)


def _run_start(columns: bytes, index: int, gap: int) -> int:
    """Where the ink at `index` starts, bridging gaps of up to `gap` columns."""
    while True:
        blank = columns.rfind(0, 0, index)
        start = blank + 1
        previous = columns.rfind(1, 0, start) if start > 0 else -1
        if previous == -1 or start - previous - 1 > gap:
            return start
        index = previous


def _run_end(columns: bytes, index: int, gap: int) -> int:
    """Where the ink at `index` ends, bridging gaps of up to `gap` columns."""
    while True:
        blank = columns.find(0, index)
        end = (len(columns) if blank == -1 else blank) - 1
        following = columns.find(1, end + 1)
        if following == -1 or following - end - 1 > gap:
            return end
        index = following
