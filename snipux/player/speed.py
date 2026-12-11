"""Stretches of a recording played faster or slower, and the two clocks that
makes.

Two times run through the player, and a value is always in one of them:

- **source time**: seconds into the recording file. The playhead, the trim's
  start and end, its cuts, these stretches and every mark's span are in it.
- **output time**: seconds into the clip an export writes. A cut takes source
  time out of it, and a stretch at 4x makes four seconds of source one of
  output. The transport's clock, the length the readout gives, a close-up's
  moves and an exporter's timestamps are in it.

The functions here go from one to the other through "pieces": what is kept,
split wherever its speed changes, as (source start, source end, times
faster). They take any numbers, so the sound of an export can use them in
frames of sound just as the window does in seconds.
"""

from __future__ import annotations

from dataclasses import dataclass

# What a stretch can be sped up to. Doubling each time because a tempo filter
# only goes to 2x, and these are whole chains of it.
TIMES = (2, 4, 8)
# Slow motion: half speed, which is also as slow as one tempo filter goes.
SLOW = 0.5

Piece = tuple[float, float, float]


@dataclass(frozen=True)
class Stretch:
    """From `start` to `end` (source time), played `times` as fast: `SLOW`
    is slow motion."""

    start: float
    end: float
    times: float


def paced(segments: list[tuple[float, float]], stretches: list[Stretch]) -> list[Piece]:
    """`segments` (what is kept, in order) split where a stretch starts or
    ends, each piece with how many times faster it goes."""
    pieces: list[Piece] = []
    for start, end in segments:
        at = start
        for stretch in stretches:
            if stretch.end <= at or stretch.start >= end:
                continue
            if stretch.start > at:
                pieces.append((at, stretch.start, 1))
            at, upto = max(at, stretch.start), min(end, stretch.end)
            pieces.append((at, upto, stretch.times))
            at = upto
        if end > at:
            pieces.append((at, end, 1))
    return pieces


def output_time(source: float, pieces: list[Piece]) -> float:
    """Where `source` (source time) comes in what is written (output time).
    Inside a cut, where what follows it starts."""
    return sum(max(0.0, min(source, end) - start) / times for start, end, times in pieces)


def source_time(output: float, pieces: list[Piece]) -> float:
    """The moment of the source shown at `output` seconds of what is written."""
    if not pieces:
        return 0.0
    left = max(0.0, output)
    for start, end, times in pieces:
        lasts = (end - start) / times
        if left <= lasts:
            return start + left * times
        left -= lasts
    return pieces[-1][1]


def output_length(pieces: list[Piece]) -> float:
    return sum((end - start) / times for start, end, times in pieces)


def stretch_at(source: float, stretches: list[Stretch]) -> Stretch | None:
    """The stretch the moment `source` (source time) is in, if any."""
    return next(
        (stretch for stretch in stretches if stretch.start <= source < stretch.end), None
    )


def times_at(source: float, stretches: list[Stretch]) -> float:
    """How many times as fast the moment `source` (source time) plays."""
    stretch = stretch_at(source, stretches)
    return 1 if stretch is None else stretch.times


def with_stretch(stretches: list[Stretch], start: float, end: float, times: float) -> list[Stretch]:
    """`stretches` with `start` to `end` set to `times` as fast: whatever was
    there before is cut back or split round it, and 1 leaves it at its own
    speed."""
    changed = []
    for stretch in stretches:
        if stretch.end <= start or stretch.start >= end:
            changed.append(stretch)
            continue
        if stretch.start < start:
            changed.append(Stretch(stretch.start, start, stretch.times))
        if stretch.end > end:
            changed.append(Stretch(end, stretch.end, stretch.times))
    if times != 1 and end > start:
        changed.append(Stretch(start, end, times))
    return sorted(changed, key=lambda stretch: stretch.start)
