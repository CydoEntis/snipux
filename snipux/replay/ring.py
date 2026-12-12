"""The pieces a buffer made of pieces keeps: the newest, adding up to at least
as long as it is to keep, and no older one."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass(frozen=True)
class Segment:
    """One piece, `seconds` long as recorded."""

    path: Path
    seconds: float


@dataclass(frozen=True)
class Tail:
    """What makes the last stretch of a buffer: `segments` in order, joined
    from `inpoint` seconds into the first."""

    segments: tuple[Segment, ...]
    inpoint: float

    @property
    def seconds(self) -> float:
        return sum(segment.seconds for segment in self.segments) - self.inpoint


def _remove(path: Path) -> None:
    path.unlink(missing_ok=True)


class SegmentRing:
    """Oldest first. A piece goes once the newer ones cover `keep_seconds`
    without it -- deleted from disk as it goes."""

    def __init__(self, keep_seconds: float, remove: Callable[[Path], None] = _remove):
        self.keep_seconds = keep_seconds
        self._remove = remove
        self._segments: list[Segment] = []

    @property
    def segments(self) -> tuple[Segment, ...]:
        return tuple(self._segments)

    @property
    def buffered_seconds(self) -> float:
        """How much a save can have: all of it, up to `keep_seconds`."""
        total = sum(segment.seconds for segment in self._segments)
        return min(total, self.keep_seconds)

    def add(self, segment: Segment) -> list[Segment]:
        """Keep `segment`, and return the pieces it made too old."""
        self._segments.append(segment)
        dropped = []
        while self._covered_without_oldest():
            oldest = self._segments.pop(0)
            self._remove(oldest.path)
            dropped.append(oldest)
        return dropped

    def last(self, seconds: float) -> Tail:
        """The newest pieces that hold the last `seconds` (at most what is
        kept), and how far into the first of them that stretch begins."""
        wanted = min(seconds, self.buffered_seconds)
        chosen: list[Segment] = []
        total = 0.0
        for segment in reversed(self._segments):
            if total >= wanted:
                break
            chosen.insert(0, segment)
            total += segment.seconds
        return Tail(tuple(chosen), max(0.0, total - wanted))

    def clear(self) -> None:
        segments, self._segments = self._segments, []
        for segment in segments:
            self._remove(segment.path)

    def _covered_without_oldest(self) -> bool:
        if len(self._segments) < 2:
            return False
        newer = sum(segment.seconds for segment in self._segments[1:])
        return newer >= self.keep_seconds
