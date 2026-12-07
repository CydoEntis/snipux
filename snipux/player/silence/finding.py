"""Where a recording is quiet, judged against its own loudness.

A fixed level would not do: one microphone puts speech at -12 dBFS and
another at -40, and a room's hiss can sit anywhere under that. So the
recording is measured first. Its loud parts are what its 95th percentile
window reaches -- the voice, or whatever else it is of, not a stray click --
and its floor what its 10th percentile does, the room with nobody talking.

Quiet is then 30 dB under the loud parts: a voice dips a long way between
syllables, but not that far, and a breath or a keyboard across the room
does. Where the floor is higher than that -- a fan, a noisy microphone --
quiet is 6 dB over the floor instead, so hiss on its own still counts as
silence. And never within 12 dB of the loud parts, so a recording that is
loud all the way through, music say, has no quiet in it at all.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# Quieter than this for longer than this is a silence, and this much of it
# is kept at each edge so the first and last sound of a word is not clipped.
LONGEST_PAUSE_S = 1.5
MARGIN_S = 0.25

_LOUD_PERCENTILE = 0.95
_FLOOR_PERCENTILE = 0.10
_BELOW_LOUD_DB = 30.0
_ABOVE_FLOOR_DB = 6.0
_HEADROOM_DB = 12.0
# Quieter than this, even at its loudest, is a track with nothing on it.
_SILENT_DB = -55.0
# What a window of exact zeros is given, there being no log of nought.
NOTHING_DB = -100.0


@dataclass(frozen=True)
class Loudness:
    """How loud each `window_s` of a recording is, in dBFS, from `first_s`
    (source time) on."""

    first_s: float
    window_s: float
    levels_db: list[float]

    @property
    def has_sound(self) -> bool:
        return bool(self.levels_db)

    @property
    def is_silent_throughout(self) -> bool:
        return threshold(self.levels_db) is None


def decibels(rms: float) -> float:
    """An RMS level, 1.0 being full scale, in dBFS."""
    return 20 * math.log10(rms) if rms > 0 else NOTHING_DB


def threshold(levels_db: list[float]) -> float | None:
    """The level under which this recording is quiet, in dBFS. None where it
    is that quiet throughout, or has no levels at all."""
    if not levels_db:
        return None
    ordered = sorted(levels_db)
    loud = _percentile(ordered, _LOUD_PERCENTILE)
    if loud < _SILENT_DB:
        return None
    floor = _percentile(ordered, _FLOOR_PERCENTILE)
    return min(loud - _HEADROOM_DB, max(loud - _BELOW_LOUD_DB, floor + _ABOVE_FLOOR_DB))


def _percentile(ordered: list[float], share: float) -> float:
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


def quiet_runs(loudness: Loudness) -> list[tuple[float, float]]:
    """Each run of quiet longer than `LONGEST_PAUSE_S`, in source time."""
    below = threshold(loudness.levels_db)
    if below is None:
        return []
    runs, began = [], None
    for index, level in enumerate([*loudness.levels_db, math.inf]):
        if level < below and began is None:
            began = index
        elif level >= below and began is not None:
            if (index - began) * loudness.window_s > LONGEST_PAUSE_S:
                runs.append((began, index))
            began = None
    first, window = loudness.first_s, loudness.window_s
    return [(first + start * window, first + end * window) for start, end in runs]


def silences(loudness: Loudness, duration: float) -> list[tuple[float, float]]:
    """What to cut, in source time: each quiet run short of a margin where
    it meets sound. Not at the ends of the recording, where there is no
    word to clip."""
    reach = loudness.first_s + len(loudness.levels_db) * loudness.window_s
    found = []
    for start, end in quiet_runs(loudness):
        start = 0.0 if start <= loudness.first_s else start + MARGIN_S
        to_the_end = end >= min(duration, reach) - loudness.window_s
        found.append((start, duration if to_the_end else end - MARGIN_S))
    return found
