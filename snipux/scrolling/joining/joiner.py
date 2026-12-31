"""Joins the frames of a page being scrolled into one tall picture.

Frames come in as they are grabbed, in any order the user scrolls. Each is
placed against the last one that could be placed, and only becomes part of the
picture when it reaches far enough past its end; one that cannot be placed is
left out, never guessed at. Everything here is in physical pixels of the
frames themselves.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QImage

from ..progress import Progress
from .offsets import AT_REST, Verdict, find_offset, fit_near, settled
from .picture import TallPicture
from .seam import find_seam
from .signature import FrameSignature
from .standing import left_behind, standing_cells, unmoved_bands

# How far past the picture's end, as a share of a frame, a frame must reach to
# be joined on. Fewer, longer strips: every cut is a chance to see one.
_JOIN_SHARE = 0.3
# How far a placement against the picture's end may differ from the one the
# frames in between add up to.
_DRIFT = 2
# After a frame was missed, or a jump of this share of a frame, the page may
# share nothing with what it is compared to. A page of rows that look alike
# then still fits a little somewhere, so it has to be sure.
_FAR = 0.5
# Two speeds this near each other, as a share, are one steady speed.
_STEADY = 0.15


@dataclass(frozen=True)
class _Placed:
    """A frame and how far down the picture its top row is."""

    image: QImage
    signature: FrameSignature
    top: int


class Joiner:
    def __init__(self) -> None:
        self._picture: TallPicture | None = None
        # The frame the picture ends with, the last one placed, and the one
        # reaching furthest past the end without having been joined on yet.
        self._end: _Placed | None = None
        self._last: _Placed | None = None
        self._waiting: _Placed | None = None
        self._end_cut = 0
        # Rows a frame, over the last two frames placed; None when they differ.
        self._steady: int | None = None
        self._speed = 0
        # Frames since the last one that could be placed.
        self._missed = 0
        self._furniture = 0

    @property
    def rows(self) -> int:
        """How tall the picture is, with the frame still waiting."""
        if self._picture is None:
            return 0
        waiting = self._waiting.top - self._end.top if self._waiting else 0
        return self._picture.rows + waiting

    @property
    def screens(self) -> float:
        """The same, in frames."""
        return self.rows / self._end.signature.rows if self._end else 0.0

    @property
    def is_full(self) -> bool:
        return self._picture is not None and self._picture.is_full

    def add(self, image: QImage) -> Progress:
        if self._picture is None:
            return self._start(image, FrameSignature.of(image))
        if self.is_full:
            return Progress.FULL
        if image.size() != self._end.image.size():
            return Progress.LOST
        signature = FrameSignature.of(image)
        verdict, top = self._locate(signature)
        if verdict is not Verdict.MOVED:
            self._missed += 1
            return _PROGRESS[verdict]
        return self._place(_Placed(image, signature, top))

    def finish(self) -> QImage:
        """The picture, with whatever was still waiting joined on."""
        if self._picture is None:
            return QImage()
        if self._waiting is not None:
            self._join(self._waiting)
        return self._picture.image()

    def _start(self, image: QImage, signature: FrameSignature) -> Progress:
        self._picture = TallPicture(image)
        self._end = self._last = _Placed(image, signature, 0)
        return Progress.STARTED

    def _locate(self, signature: FrameSignature) -> tuple[Verdict, int]:
        """Where a frame is: from the last one placed, or failing that from
        the end of the picture, which is where scrolling back leads."""
        expected = self._steady and self._steady * (self._missed + 1)
        verdict, top = self._from(self._last, signature, expected)
        if verdict is not Verdict.LOST:
            return verdict, top
        for known in (self._waiting, self._end):
            if known is None or known is self._last:
                continue
            found, top = self._from(known, signature, None)
            if found is Verdict.MOVED:
                return found, top
            if found is Verdict.STILL:
                return Verdict.MOVED, known.top
        return verdict, 0

    def _from(
        self, known: _Placed, signature: FrameSignature, expected: int | None
    ) -> tuple[Verdict, int]:
        offset = find_offset(known.signature, signature, expected, self._furniture)
        is_far = self._missed or abs(offset.rows) > _FAR * signature.rows
        if offset.verdict is Verdict.MOVED and is_far and not offset.is_sure:
            return Verdict.LOST, known.top
        return offset.verdict, known.top + offset.rows

    def _place(self, placed: _Placed) -> Progress:
        if placed.top <= self._end.top:
            self._note(placed)
            return Progress.MOVED
        exact = self._against_end(placed)
        if exact is None and self._waiting is not None:
            self._join(self._waiting)
            exact = self._against_end(placed)
        if exact is None:
            return Progress.UNSURE
        self._note(exact)
        self._extend(exact)
        return Progress.MOVED

    def _note(self, placed: _Placed) -> None:
        speed = (placed.top - self._last.top) // (self._missed + 1)
        steady = abs(speed - self._speed) <= _STEADY * abs(speed)
        self._speed, self._steady = speed, speed if steady else None
        self._missed = 0
        self._last = placed

    def _extend(self, placed: _Placed) -> None:
        if self._waiting is None or placed.top >= self._waiting.top:
            self._waiting = placed
        reach = self._waiting.top - self._end.top
        if reach >= _JOIN_SHARE * placed.signature.rows:
            self._join(self._waiting)

    def _against_end(self, placed: _Placed) -> _Placed | None:
        """`placed` measured against the picture's end itself, so that small
        errors between the frames on the way cannot add up."""
        end, rows = self._end, placed.signature.rows
        offset = placed.top - end.top
        if offset >= rows:
            return None
        bands = unmoved_bands(end.signature, placed.signature)
        standing = standing_cells(end.signature, placed.signature, bands)
        pair = end.signature, placed.signature
        fit = fit_near(*pair, offset, standing, reach=0)
        if fit is None or fit.share < AT_REST:
            fit = fit_near(*pair, offset, standing, _DRIFT)
        if fit is not None:
            fit = settled(*pair, fit, standing)
        if fit is None or not fit.believable or fit.rows <= 0:
            return None
        if self._cut(placed, fit.rows) is None:
            return None
        return _Placed(placed.image, placed.signature, end.top + fit.rows)

    def _cut(self, placed: _Placed, offset: int) -> int | None:
        return find_seam(
            self._end.signature, placed.signature, offset, self._end_cut
        )

    def _join(self, placed: _Placed) -> None:
        offset = placed.top - self._end.top
        seam = self._cut(placed, offset)
        self._waiting = None
        if seam is None:
            return
        self._picture.add(placed.image, offset, seam)
        self._furniture = left_behind(self._end.signature, placed.signature, offset)
        self._end, self._end_cut = placed, seam


_PROGRESS = {
    Verdict.STILL: Progress.STILL,
    Verdict.AMBIGUOUS: Progress.UNSURE,
    Verdict.LOST: Progress.LOST,
}
