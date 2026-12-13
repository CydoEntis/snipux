"""The takes of an instant replay kept by ffmpeg's segment muxer: one ffmpeg
each, from when it starts until a save, a recording or the end stops it.

A take's pieces of video are listed by ffmpeg as it finishes each, start and
end in the take's own video time. Its sound is heard by snipux into rows of
WAV files (`WavePieces`), in the take's sound time, which runs ahead of the
video by `lead` -- the moment ffmpeg took to grab its first frame, known
only once the take has stopped (`recording/windows/fast/mux.py` says how).
"""

from __future__ import annotations

import csv
import io
import math
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path


# A keyframe every second in a replay: a save is cut there, with the picture
# copied, so it is at most this much longer than asked for -- within what
# `app/replay/finishing.py` lets go without an export.
KEYFRAME_SECONDS = 1


@dataclass
class Listed:
    """One finished piece of video: its take, and where in it."""

    path: Path
    take: int
    start: float
    end: float

    @property
    def seconds(self) -> float:
        return max(0.0, self.end - self.start)


@dataclass
class RingTake:
    number: int
    listing: Path
    # The sound's tracks (`WavePieces`), mix first; empty without sound.
    tracks: list = field(default_factory=list)
    # How far the sound runs ahead of the video, once the take has ended.
    lead: float | None = None
    seen: set = field(default_factory=set)

    @property
    def ended(self) -> bool:
        return self.lead is not None


def listed_pieces(take: RingTake, folder: Path) -> list[Listed]:
    """The pieces ffmpeg has finished since last asked, in order. Only
    whole lines: the one being written may not be."""
    try:
        text = take.listing.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    complete = text[: text.rfind("\n") + 1]
    found = []
    for row in csv.reader(io.StringIO(complete)):
        if len(row) < 3 or row[0] in take.seen:
            continue
        try:
            start, end = float(row[1]), float(row[2])
        except ValueError:
            continue
        take.seen.add(row[0])
        found.append(Listed(folder / row[0], take.number, start, end))
    return found


def sound_for_piece(take: RingTake, piece: Listed) -> list[list[tuple[Path, float, float]]] | None:
    """Per track, the stretches of sound that go with `piece`; None where
    the take had no sound, or none for all of it."""
    if not take.tracks or take.lead is None:
        return None
    start, end = piece.start + take.lead, piece.end + take.lead
    per_track = [track.stretches(start, end) for track in take.tracks]
    for stretches in per_track:
        if sum(to - frm for _path, frm, to in stretches) < piece.seconds - 0.1:
            return None
    return per_track


def keep_copies(paths: list[Path], folder: Path, copied: dict[Path, Path]) -> list[Path]:
    """A second name in `folder` for each of `paths`, so the ring deleting its
    own leaves these; a copy where the disk has no such thing. `copied` is
    what has been kept already, so a file two pieces share is kept once."""
    kept = []
    for path in paths:
        if path not in copied:
            target = folder / path.name
            try:
                os.link(path, target)
            except OSError:
                shutil.copy2(path, target)
            copied[path] = target
        kept.append(copied[path])
    return kept


def cut_at_keyframe(inpoint: float) -> float:
    """The keyframe at or before `inpoint` seconds into a piece, which is
    where a copied picture can begin: every piece starts on one, and they
    come every `KEYFRAME_SECONDS` after it."""
    return math.floor(inpoint / KEYFRAME_SECONDS + 1e-6) * KEYFRAME_SECONDS


def joined_entries(paths: list[Path], sound: list, inpoint: float) -> tuple[list, list[list]]:
    """The concat entries of the picture -- the first piece from `inpoint`
    -- and of each sound track, the same stretch of each piece; no tracks
    where any piece has no sound, which would leave the rest out of step."""
    video = [(paths[0], inpoint, None), *paths[1:]] if inpoint > 0 else list(paths)
    if not sound or any(per_track is None for per_track in sound):
        return video, []
    count = min(len(per_track) for per_track in sound)
    tracks = []
    for n in range(count):
        first = _skipped(sound[0][n], inpoint)
        tracks.append([*first, *(entry for per_track in sound[1:] for entry in per_track[n])])
    return video, tracks


def _skipped(stretches: list, seconds: float) -> list:
    """`stretches` without their first `seconds`."""
    kept = []
    for path, start, end in stretches:
        cut = min(seconds, end - start)
        seconds -= cut
        if end - start - cut > 0:
            kept.append((path, start + cut, end))
    return kept
