"""From what each frame showed, to one box per value with the time it is on.

A value seen on frame after frame at about the same place is one box,
covering everywhere it was, for one span. That span runs from the last
frame *known* not to show it to the first frame known not to show it
again, and a little more: it appeared some time after the one and was gone
some time before the other, and a box shown a moment early or late costs
nothing, where one a moment short shows the value. A frame `sampling` did
not read is not known either way, so a span stretches across it.

Times are seconds into the source, as a mark's `span` is.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QRectF

from ..times import FOREVER_S
from .places import overlap
from .sampling import Sample

# Beyond the frames known not to show it: two frames at 20 fps, for a frame
# is timed to the millisecond and a mark's edge is compared against that.
PAD_S = 0.1
# Missed for no longer than this and then back at the same place, it is the
# same value: a read that missed it, or a caret over it, not a second one.
MISSED_FOR_S = 1.5
# This much of the larger of the two in both is the same place. Of the
# larger, so that something drifting slowly across the screen is followed
# by a few boxes rather than smeared into one that covers all its path.
_SAME_PLACE = 0.5


@dataclass(frozen=True)
class Covered:
    """Where to put one box, in video pixels, and when: None for all of it."""

    rect: QRectF
    span: tuple[float, float] | None


@dataclass
class _Track:
    rect: QRectF
    # The last time known not to show it, before it was first seen; None if
    # it was on the first frame looked at.
    since: float | None
    seen_last: float
    # The first time after `seen_last` known not to show it.
    gone_at: float | None = None


def covered(samples: Sequence[Sample]) -> list[Covered]:
    """One `Covered` per value, in the order they were first seen."""
    tracks: list[_Track] = []
    following: list[_Track] = []
    known_at: float | None = None
    for sample in samples:
        if sample.places is None:
            continue
        seen = _follow(following, tracks, sample, known_at)
        for track in list(following):
            if any(track is other for other in seen):
                continue
            if track.gone_at is None:
                track.gone_at = sample.at
            if sample.at - track.seen_last > MISSED_FOR_S:
                following.remove(track)
        known_at = sample.at
    return [_covered(track) for track in tracks]


def _follow(
    following: list[_Track], tracks: list[_Track], sample: Sample, known_at: float | None
) -> list[_Track]:
    """Each place on `sample` added to the track it carries on, or a new one."""
    seen: list[_Track] = []
    for place in sample.places:
        unseen = [track for track in following if not any(track is other for other in seen)]
        track = next(
            (track for track in unseen if overlap(place, track.rect, of_larger=True) >= _SAME_PLACE),
            None,
        )
        if track is None:
            track = _Track(QRectF(place), since=known_at, seen_last=sample.at)
            following.append(track)
            tracks.append(track)
        else:
            track.rect = track.rect.united(place)
            track.seen_last = sample.at
            track.gone_at = None
        seen.append(track)
    return seen


def _covered(track: _Track) -> Covered:
    start = 0.0 if track.since is None else max(0.0, track.since - PAD_S)
    end = FOREVER_S if track.gone_at is None else track.gone_at + PAD_S
    if start == 0.0 and end == FOREVER_S:
        return Covered(track.rect, None)
    return Covered(track.rect, (start, end))
