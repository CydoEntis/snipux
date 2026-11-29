"""What is kept of a recording."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..design import tokens


@dataclass
class TrimState:
    """What the rail draws and the export reads.

    `duration` is the source's; `start`/`end` are the range being kept, and
    `cuts` what is left out of the middle of it: from the first time up to
    the second, in order and clear of one another.
    Kept as one object because every readout in the window -- the canvas
    badge, the transport's time, the trim row's sentence, the export
    estimate -- is a different phrasing of these three numbers, and they
    must never disagree.
    """

    duration: float = 0.0
    start: float = 0.0
    end: float = 0.0
    position: float = 0.0
    cuts: list[tuple[float, float]] = field(default_factory=list)
    # The source's own rate: nothing shorter than a frame is a piece of it.
    fps: float = float(tokens.PLAYER_FPS)

    @property
    def segments(self) -> list[tuple[float, float]]:
        """What is kept, piece by piece."""
        least = 0.5 / self.fps
        pieces, at = [], self.start
        for start, end in self.cuts:
            if end <= at or start >= self.end:
                continue
            if start - at > least:
                pieces.append((at, start))
            at = end
        if self.end - at > least:
            pieces.append((at, self.end))
        return pieces

    @property
    def gaps(self) -> list[tuple[float, float]]:
        """What is left out between those."""
        pieces = self.segments
        return [(one[1], two[0]) for one, two in zip(pieces, pieces[1:])]

    @property
    def span(self) -> tuple[float, float]:
        """From the first that is kept to the last. Not `start` and `end`
        where a cut reaches one of them."""
        pieces = self.segments
        return (pieces[0][0], pieces[-1][1]) if pieces else (self.start, self.end)

    def within(self, seconds: float) -> float:
        """How far into what is kept `seconds` of the source is."""
        return sum(
            max(0.0, min(seconds, end) - start) for start, end in self.segments
        )

    def in_gap(self, seconds: float) -> bool:
        """Whether a frame from `seconds` is left out. A frame's own time is
        rounded on its way here, hence the slack."""
        seconds += 0.4 / self.fps
        return any(start <= seconds < end for start, end in self.gaps)

    def cut_out(self, start: float, end: float) -> bool:
        """Leave `start` up to `end` out as well. False, and nothing is,
        where that would leave next to nothing."""
        start, end = max(0.0, start), min(self.duration, end)
        before = self.cuts
        apart = [cut for cut in before if cut[1] < start or cut[0] > end]
        for cut in before:
            if cut not in apart:
                start, end = min(start, cut[0]), max(end, cut[1])
        self.cuts = sorted([*apart, (start, end)])
        if self.kept < tokens.PlayerMetric.MIN_RANGE_S:
            self.cuts = before
            return False
        return True

    @property
    def kept(self) -> float:
        return sum(end - start for start, end in self.segments)

    @property
    def cut(self) -> float:
        return max(0.0, self.duration - self.kept)

    @property
    def trimmed(self) -> bool:
        # A hair of slack: dragging a handle to the very end lands within a
        # rounding error of the duration, and calling that "trimmed" would
        # claim a cut nobody made.
        return bool(self.gaps) or self.kept < self.duration - 0.05

    @property
    def cut_is_reportable(self) -> bool:
        """Whether the cut figure is worth printing.

        `cut` is shown as mm:ss, so anything under a second renders as
        "−00:00 cut" -- a clause that says a cut happened and then reports
        nothing, which reads as a bug. Below a second the trim is real but
        not sayable at this precision, so the clause is left off.
        """
        return self.trimmed and self.cut >= 1.0
