"""The effects a recording has, as the stretches of it they cover."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ...i18n import tr
from ...shapes import Blur, CloseUp, Pixelate, Redact, Shape
from ..trim import TrimState
from .kinds import kind_of


@dataclass(frozen=True)
class Segment:
    """`start` to `end` is source time. A cut or a change of speed is number
    `index` of the trim's; a zoom, a hide or a mark is `mark`."""

    kind: str
    start: float
    end: float
    index: int = -1
    mark: Shape | None = None
    times: float = 1.0

    @property
    def label(self) -> str:
        if self.kind == "speed":
            return tr("{times}× speed", times=f"{self.times:g}")
        return kind_of(self.kind).label


def kind_of_mark(mark: Shape) -> str:
    if isinstance(mark, CloseUp):
        return "zoom"
    if isinstance(mark, (Blur, Pixelate, Redact)):
        return "hide"
    return "mark"


def of_mark(mark: Shape, duration: float) -> Segment:
    start, end = mark.span or (0.0, duration)
    return Segment(kind_of_mark(mark), start, min(end, duration), mark=mark)


def segments(
    trim: TrimState, marks: Sequence[Shape], selected: Shape | None = None
) -> list[Segment]:
    """Every effect, in the order they are drawn. A mark that is no effect is
    among them only while it is `selected`."""
    found = [
        Segment("cut", start, end, index=index)
        for index, (start, end) in enumerate(trim.cuts)
    ]
    found += [
        Segment("speed" if each.times > 1 else "slow", each.start, each.end,
                index=index, times=each.times)
        for index, each in enumerate(trim.stretches)
    ]
    found += [
        of_mark(mark, trim.duration)
        for mark in marks
        if kind_of_mark(mark) != "mark" or mark is selected
    ]
    return found
