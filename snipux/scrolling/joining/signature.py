"""What the joiner remembers of one frame: two reduced greyscale copies, each
one row per row of pixels but only a few columns wide.

Both are averages over a column's width, so a caret, a noisy pixel or a text
edge redrawn a sub-pixel off barely moves them. The coarse copy is for trying
every offset; the fine one is for telling the few that survive apart.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import cached_property

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from . import lanes

COARSE_COLUMNS = 64
FINE_COLUMNS = 192
# A frame is compared in the same time however tall it is: past these many
# cells it gets fewer columns.
_COARSE_CELLS, _FINE_CELLS = 60_000, 150_000

# In halved grey levels: a step between rows this small is noise, not an edge.
_EDGE_STEP = 2
# And a cell this close to where it was has not changed.
SAME_STEP = 1

_DARKENS = lanes.where(lambda step: step > _EDGE_STEP)
_LIGHTENS = lanes.where(lambda step: step < -_EDGE_STEP)
_IS_EDGE = lanes.where(lambda step: abs(step) > _EDGE_STEP)
_STEPS = [
    (limit, lanes.where(lambda step, limit=limit: abs(step) > limit))
    for limit in (_EDGE_STEP, 4, 7, 10, 14, 19, 25, 32, 40)
]


def _reduced(image: QImage, columns: int) -> bytes:
    """`image` as halved grey, `columns` wide and its own height."""
    grey = image.scaled(
        columns,
        image.height(),
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    ).convertToFormat(QImage.Format.Format_Grayscale8)
    stride = grey.bytesPerLine()
    whole = grey.constBits()[:stride * grey.height()].tobytes()
    if stride != columns:
        whole = b"".join(
            whole[row * stride : row * stride + columns] for row in range(grey.height())
        )
    return whole.translate(lanes.HALVE)


@dataclass(frozen=True)
class Grid:
    """A reduced copy: halved grey, a byte a cell."""

    columns: int
    rows: int
    cells: bytes

    @property
    def count(self) -> int:
        return self.columns * self.rows

    @cached_property
    def lanes(self) -> int:
        return lanes.from_bytes(self.cells)

    @cached_property
    def softened(self) -> "Grid":
        """Each row mixed half and half with the one below: what the frame
        looks like half a row further down, caught mid-scroll."""
        row_bits = 8 * self.columns
        last = self.lanes >> (row_bits * (self.rows - 1))
        below = self.lanes >> row_bits | last << (row_bits * (self.rows - 1))
        halves = lanes.filled(0x7F, self.count)
        mixed = (self.lanes >> 1 & halves) + (below >> 1 & halves)
        return Grid(self.columns, self.rows, lanes.to_bytes(mixed, self.count))

    @cached_property
    def row_steps(self) -> bytes:
        """Each cell less the one under it, as difference lanes."""
        count = self.count - self.columns
        grid = lanes.difference(
            self.lanes & ((1 << (8 * count)) - 1), self.lanes >> (8 * self.columns), count
        )
        return lanes.to_bytes(grid, count)

    @cached_property
    def edges(self) -> tuple[int, int]:
        """0xFF in each cell with darker, and with lighter, content right
        under it: the horizontal edges the search lines up."""
        return (
            lanes.from_bytes(self.row_steps.translate(_DARKENS)),
            lanes.from_bytes(self.row_steps.translate(_LIGHTENS)),
        )

    @cached_property
    def contrast(self) -> int:
        """How strong the content is: the step at least half the edges make,
        in halved grey levels."""
        strengths = [
            (limit, self.row_steps.translate(table).count(b"\xff"))
            for limit, table in _STEPS
        ]
        edges = strengths[0][1]
        return max(limit for limit, count in strengths if 2 * count >= edges)

    @cached_property
    def texture(self) -> int:
        """0xFF in every cell that has content beside or under it. Blank
        cells agree at any offset, so only these are evidence of one."""
        down = lanes.from_bytes(self.row_steps.translate(_IS_EDGE))
        count = self.count - 1
        across = lanes.difference(
            self.lanes & ((1 << (8 * count)) - 1), self.lanes >> 8, count
        )
        # The last column's right-hand neighbour is the next row's first
        # cell. A false edge there is one cell in a row and costs nothing.
        side = lanes.from_bytes(lanes.to_bytes(across, count).translate(_IS_EDGE))
        return down | (down << (8 * self.columns)) | side


@dataclass(frozen=True)
class FrameSignature:
    """One frame, reduced. `rows` is its height in physical pixels."""

    width: int
    rows: int
    coarse: Grid
    fine: Grid

    @cached_property
    def softened(self) -> "FrameSignature":
        return replace(self, fine=self.fine.softened)

    @classmethod
    def of(cls, image: QImage) -> "FrameSignature":
        if image.format() != QImage.Format.Format_RGB32:
            image = image.convertToFormat(QImage.Format.Format_RGB32)
        width, rows = image.width(), image.height()
        # Never so narrow that a cell is a couple of pixels: an average over
        # fewer is no longer steady when text is redrawn a fraction off.
        coarse = max(4, min(COARSE_COLUMNS, width // 8, _COARSE_CELLS // rows))
        fine = max(4, min(FINE_COLUMNS, width // 4, _FINE_CELLS // rows))
        return cls(
            width,
            rows,
            Grid(coarse, rows, _reduced(image, coarse)),
            Grid(fine, rows, _reduced(image, fine)),
        )
