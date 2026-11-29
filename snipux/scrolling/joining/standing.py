"""What stays put in a window while the page in it moves: headers, footers,
sidebars and floating buttons."""

from __future__ import annotations

from dataclasses import dataclass

from . import lanes
from .agreement import Overlap, fixed_cells, unchanged_cells
from .signature import FrameSignature

# The scrollbar may move beside a header: this many physical pixels at the
# right edge are not asked whether a row has changed.
_SCROLLBAR = 36
# How far from the edge, as a share of the frame, something that stays put is
# looked for; further in than this it is not a header or a footer.
_BAND_REACH = 0.4
# How much of a row's content must stay put for the row to have, and how many
# of a band's rows.
_BAND_HELD = 0.4
_BAND_ROWS = 0.6
# The share of a column's cells that make it part of a sidebar.
_SIDEBAR_ROWS = 0.1


@dataclass(frozen=True)
class Bands:
    """Heights in rows, from the top and from the bottom of a frame."""

    header: int
    footer: int


def unmoved_bands(earlier: FrameSignature, later: FrameSignature) -> Bands:
    """The rows at either edge that did not change at all: the header and the
    footer, and any blank rows beside them, which say nothing either."""
    columns, count = later.fine.columns, later.fine.count
    unchanged = unchanged_cells(earlier.fine, later.fine)
    margin = min(-(-_SCROLLBAR * columns // later.width), columns // 4)
    cells = lanes.to_bytes(unchanged, count)
    moving = [
        row
        for row in range(later.rows)
        if cells.count(b"\0", row * columns, (row + 1) * columns - margin)
    ]
    if not moving:
        return Bands(0, 0)
    return Bands(moving[0], later.rows - 1 - moving[-1])


def standing_cells(
    earlier: FrameSignature, later: FrameSignature, bands: Bands
) -> int:
    """What can say nothing about the move, as a fine mask: content that has
    not changed, and the whole of `bands`, so that a header's blank parts are
    not compared with the text that went under them."""
    columns, count = later.fine.columns, later.fine.count
    body = lanes.rows_between(bands.header, later.rows - bands.footer, columns)
    edges = lanes.filled(0xFF, count) & ~body
    return fixed_cells(earlier.fine, later.fine) | edges


def left_behind(earlier: FrameSignature, later: FrameSignature, offset: int) -> int:
    """The cells that stayed put while the page moved by `offset`, as a fine
    mask: `fixed_cells` that the move contradicts. In a list of like rows a
    cell can hold the same thing again and have moved all the same."""
    wrong = Overlap(earlier, later, offset, 0).disagreeing()
    contradicted = wrong | wrong << (8 * later.fine.columns * offset)
    return fixed_cells(earlier.fine, later.fine) & contradicted


def recognised_bands(fixed: int, frame: FrameSignature) -> Bands:
    """The header and the footer `left_behind` shows in `frame`."""
    columns, rows = frame.fine.columns, frame.rows
    reach = int(rows * _BAND_REACH)
    beside = _beside_sidebars(fixed, frame, reach)
    held = lanes.row_counts(fixed & beside, frame.fine.count, columns)
    content = lanes.row_counts(frame.fine.texture & beside, frame.fine.count, columns)
    votes = [
        None if not all_of else kept >= _BAND_HELD * all_of
        for kept, all_of in zip(held, content)
    ]
    return Bands(_band(votes[:reach]), _band(votes[::-1][:reach]))


def _beside_sidebars(fixed: int, frame: FrameSignature, reach: int) -> int:
    """All but the columns that stay put between the two bands: those stay put
    all the way down, and say nothing about a header."""
    columns = frame.fine.columns
    cells = lanes.to_bytes(fixed, frame.fine.count)
    middle = cells[reach * columns : len(cells) - reach * columns]
    tall = len(middle) // columns * _SIDEBAR_ROWS
    row = bytes(
        0 if middle[column::columns].count(b"\xff") > tall else 0xFF
        for column in range(columns)
    )
    return lanes.from_bytes(row * frame.rows)


def _band(votes: list[bool | None]) -> int:
    """How deep a band reaches from the edge: to the last row that stayed put
    with most of the rows before it."""
    depth, kept, seen = 0, 0, 0
    for row, vote in enumerate(votes):
        if vote is None:
            continue
        seen += 1
        kept += vote
        if vote and kept >= _BAND_ROWS * seen:
            depth = row + 1
    return depth
