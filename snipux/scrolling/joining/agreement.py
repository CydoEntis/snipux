"""How well two frames agree when one is slid over the other."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from itertools import groupby
from math import sqrt

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from . import lanes
from .signature import SAME_STEP, FrameSignature, Grid

# How a compared cell is marked: the more bits, the better it agrees, so that
# counting bits adds the marks up. 0 also marks a cell that was not compared,
# which is why those are counted apart.
NEAR, CLOSE, FAR, WRONG = 0xFF, 0x3F, 0x03, 0x00
# How far apart two cells may be for each mark, as a share of the frame's own
# contrast: grey text on black differs from other grey text by very little.
# Text redrawn half a pixel off lands in CLOSE; two different lines of text
# land mostly in FAR and WRONG.
_NEAR_SHARE, _CLOSE_SHARE, _FAR_SHARE = 0.25, 0.6, 1.2
# Cells in a row of text stand or fall together, so a ratio is trusted as if
# it came from this many times fewer of them.
_CELLS_PER_WITNESS = 20
# A patch is this many cells. It agrees when its mean mark is this high:
# exactly, for a page at rest, or well, for one caught between two pixels.
_PATCH_COLUMNS, _PATCH_ROWS = 12, 16
_WELL, _EXACTLY = 0.6, 0.9
# One below this is plainly wrong, and how much of a row of patches may be.
_ROUGHLY, _SLIP = 0.5, 0.1
# Where most of the page is the very same, what is not exact is wrong: a list
# slid to another of its rows differs in one short label a row.
_HARDLY = 0.02


def _mark(gap: float, contrast: int) -> int:
    if gap <= max(contrast * _NEAR_SHARE, 1):
        return NEAR
    if gap <= contrast * _CLOSE_SHARE:
        return CLOSE
    return FAR if gap <= contrast * _FAR_SHARE else WRONG


class _Tables:
    """`bytes.translate` tables from a difference lane to its mark."""

    def __init__(self, contrast: int):
        marks = [_mark(abs(lane - lanes.EQUAL), contrast) for lane in range(256)]
        self.marks = bytes(marks)
        # The same marks as a level, for averaging.
        self.levels = bytes(255 * mark.bit_count() // 8 for mark in marks)
        self.disagrees = bytes(0 if mark >= CLOSE else 0xFF for mark in marks)
        self.agrees = bytes(0xFF if mark == NEAR else 0 for mark in marks)


_tables = lru_cache(maxsize=None)(_Tables)
_SAME = lanes.where(lambda step: abs(step) <= SAME_STEP)
_IDENTICAL = lanes.where(lambda step: step == 0)


@dataclass(frozen=True)
class Agreement:
    """What the cells compared at `offset` say of it."""

    offset: int
    # The mean mark, 0 to 1.
    mean: float
    compared: int

    def trusted(self, share: float) -> float:
        """`share`, less what it might be off by with this few cells."""
        if not self.compared:
            return -1.0
        return share - 1 / sqrt(self.compared / _CELLS_PER_WITNESS)


def unchanged_cells(earlier: Grid, later: Grid) -> int:
    """0xFF where both frames show the same thing, blank or not, in the same
    place."""
    gaps = lanes.difference(later.lanes, earlier.lanes, later.count)
    return lanes.from_bytes(lanes.to_bytes(gaps, later.count).translate(_SAME))


def fixed_cells(earlier: Grid, later: Grid) -> int:
    """The unchanged cells with something in them: what stays put while the
    page moves, and all of a page that does not."""
    return unchanged_cells(earlier, later) & (later.texture | earlier.texture)


@dataclass(frozen=True)
class Patches:
    """The compared cells by patch: the mean mark over each and how much of it
    was compared, both 0 to 255, `wide` patches a row.

    By patch and not by cell, because a video or an advert disagrees in one
    place and leaves the rest of the page agreeing perfectly, while a wrong
    offset disagrees a little everywhere.
    """

    levels: bytes
    contents: bytes
    wide: int

    @property
    def agreeing_share(self) -> float:
        """The share of what was compared that lies in patches that agree, the
        mean of how much agrees well and how much agrees exactly."""
        total = sum(self.contents)
        agreeing = sum(
            content * ((level >= _WELL * content) + (level >= _EXACTLY * content))
            for level, content in zip(self.levels, self.contents)
            if content
        )
        return agreeing / (2 * total) if total else 0.0

    def _rows(self, right: float, slip: float) -> list[tuple[int, bool]]:
        """Each row of patches with anything in it: how much, and whether
        more than `slip` of it is below `right`."""
        rows = []
        for start in range(0, len(self.contents), self.wide):
            contents = self.contents[start : start + self.wide]
            levels = self.levels[start : start + self.wide]
            total = sum(contents)
            wrong = sum(
                content
                for level, content in zip(levels, contents)
                if level < right * content
            )
            if total:
                rows.append((total, wrong > slip * total))
        return rows

    @property
    def longest_run(self) -> float:
        """The share of what was compared in the longest run of rows of
        patches where nothing disagrees."""
        return self._longest(_ROUGHLY, _SLIP)

    @property
    def exact_run(self) -> float:
        """The same, where everything is the very same."""
        return self._longest(_EXACTLY, _HARDLY)

    def _longest(self, right: float, slip: float) -> float:
        runs = [
            sum(total for total, _ in run)
            for wrong, run in _runs(self._rows(right, slip))
            if not wrong
        ]
        total = sum(self.contents)
        return max(runs, default=0) / total if total else 0.0

    def wrong_stretches(self, at_rest: bool) -> int:
        """In how many separate places down the frame something disagrees. A
        video or an advert is one each; a list slid to the wrong row has a
        label that does not match every few rows, however alike the rest."""
        right, slip = (_EXACTLY, _HARDLY) if at_rest else (_ROUGHLY, _SLIP)
        return sum(wrong for wrong, _ in _runs(self._rows(right, slip)))


def _runs(rows: list[tuple[int, bool]]):
    return groupby(rows, key=lambda row: row[1])


class Overlap:
    """`later` slid `offset` rows up over `earlier`, as a page that moved up
    by that much: the cells both hold, compared.

    `ignored` is in cells of either frame: what it covers is left out both
    where it was and where it is now. Rows here are `later`'s, from the first
    that is shared.
    """

    def __init__(
        self, earlier: FrameSignature, later: FrameSignature, offset: int, ignored: int
    ):
        old, new = earlier.fine, later.fine
        row_bits = 8 * new.columns
        old_drop, new_drop = max(offset, 0) * row_bits, max(-offset, 0) * row_bits
        self.columns = new.columns
        self._tables = _tables(min(old.contrast, new.contrast))
        self.count = (new.rows - abs(offset)) * new.columns
        keep = lanes.filled(0xFF, self.count)
        self._gaps = lanes.to_bytes(
            lanes.difference(
                (new.lanes >> new_drop) & keep, (old.lanes >> old_drop) & keep, self.count
            ),
            self.count,
        )
        # Blank over blank agrees at any offset and says nothing.
        looked_at = new.texture >> new_drop | old.texture >> old_drop
        left_out = ignored >> new_drop | ignored >> old_drop
        self.compared = looked_at & ~left_out & keep

    def agreement(self, offset: int) -> Agreement:
        compared = self.compared.bit_count() // 8
        if not compared:
            return Agreement(offset, 0.0, 0)
        marks = lanes.from_bytes(self._gaps.translate(self._tables.marks)) & self.compared
        return Agreement(offset, marks.bit_count() / (8 * compared), compared)

    @property
    def identical_share(self) -> float:
        """The share of what is compared that is the very same, which only a
        page at rest is, and only at its exact row."""
        compared = self.compared.bit_count()
        same = lanes.from_bytes(self._gaps.translate(_IDENTICAL)) & self.compared
        return same.bit_count() / compared if compared else 0.0

    def patches(self) -> "Patches":
        marks = lanes.from_bytes(self._gaps.translate(self._tables.levels))
        wide = max(self.columns // _PATCH_COLUMNS, 1)
        return Patches(
            self._averaged(marks & self.compared, wide),
            self._averaged(self.compared, wide),
            wide,
        )

    def _averaged(self, grid: int, wide: int) -> bytes:
        """The mean of `grid` over each patch; Qt averages far faster than a
        loop could."""
        rows = self.count // self.columns
        cells = lanes.to_bytes(grid, self.count)
        image = QImage(
            cells, self.columns, rows, self.columns, QImage.Format.Format_Grayscale8
        )
        tall = max(rows // _PATCH_ROWS, 1)
        small = image.scaled(
            wide,
            tall,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        ).convertToFormat(QImage.Format.Format_Grayscale8)
        return b"".join(small.constScanLine(y)[:wide].tobytes() for y in range(tall))

    def agreeing(self) -> int:
        return lanes.from_bytes(self._gaps.translate(self._tables.agrees)) & self.compared

    def disagreeing(self) -> int:
        return lanes.from_bytes(self._gaps.translate(self._tables.disagrees)) & self.compared

    def wrong_shares(self) -> list[float]:
        """The share of each row's compared cells that disagree, 0 for a row
        with nothing to compare."""
        compared = lanes.row_counts(self.compared, self.count, self.columns)
        wrong = lanes.row_counts(self.disagreeing(), self.count, self.columns)
        return [bad / of if of else 0.0 for bad, of in zip(wrong, compared)]


def agreement_at(
    earlier: FrameSignature, later: FrameSignature, offset: int, ignored: int
) -> Agreement:
    return Overlap(earlier, later, offset, ignored).agreement(offset)
