"""Which frames of the source an export holds, and where in it each one is."""

from __future__ import annotations

from dataclasses import dataclass, field

from .. import speed
from ..speed import Stretch
from ..trim import TrimState


@dataclass(frozen=True)
class KeptRange:
    """`start` to `end` of the source, in seconds, without its `gaps`, and
    with its `stretches` played faster or slower. All of those are source time; what
    `offset` gives is output time."""

    start: float
    end: float
    gaps: list[tuple[float, float]]
    stretches: list[Stretch] = field(default_factory=list)

    @classmethod
    def of(cls, state: TrimState) -> KeptRange:
        return cls(*state.span, state.gaps, list(state.stretches))

    @property
    def _pieces(self) -> list[speed.Piece]:
        edges = [self.start, *(edge for gap in self.gaps for edge in gap), self.end]
        return speed.paced(list(zip(edges[::2], edges[1::2])), self.stretches)

    def offset(self, position: float) -> float:
        """Where in what is written `position` of the source is."""
        return speed.output_time(position, self._pieces)

    @property
    def length(self) -> float:
        return max(0.001, self.offset(self.end))

    def is_before(self, position: float, fps: float) -> bool:
        # Half a frame's grace, for the same reason ffmpeg is given one --
        # and no more: the frames before the in-point arrive first, all of
        # them were laid on top of each other at zero, and the encoder
        # refuses a timestamp that does not increase.
        return position < self.start - 0.5 / fps

    def is_after(self, position: float, fps: float) -> bool:
        # Short of the out-point by less, for a frame that starts on it is
        # the first one cut.
        return position > self.end - 0.4 / fps

    def in_gap(self, position: float, fps: float) -> bool:
        early = position + 0.4 / fps
        return any(first <= early < last for first, last in self.gaps)

    def skips(self, position: float, fps: float) -> bool:
        """Whether the frame from `position` is one a faster stretch leaves
        out: at 4x, three of every four, counted from where it starts. The
        frames kept then come at the source's own rate."""
        stretch = speed.stretch_at(position + 0.4 / fps, self.stretches)
        if stretch is None or stretch.times <= 1:
            return False
        return round((position - stretch.start) * fps) % stretch.times != 0
