"""Which frames of the source an export holds, and where in it each one is."""

from __future__ import annotations

from dataclasses import dataclass

from ..trim import TrimState


@dataclass(frozen=True)
class KeptRange:
    """`start` to `end` of the source, in seconds, without its `gaps`."""

    start: float
    end: float
    gaps: list[tuple[float, float]]

    @classmethod
    def of(cls, state: TrimState) -> KeptRange:
        return cls(*state.span, state.gaps)

    def offset(self, position: float) -> float:
        """Where in what is written `position` of the source is."""
        before = sum(
            min(position, last) - first for first, last in self.gaps if first < position
        )
        return max(0.0, position - self.start - before)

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
