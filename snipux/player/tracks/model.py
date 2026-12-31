"""What has been done to each of a recording's audio tracks."""

from __future__ import annotations

from dataclasses import dataclass

# The audio streams of a recording with both sounds, in the file's order:
# the two mixed, then the computer's sound, then the microphone
# (`recording.gpu_screen_recorder`'s `_audio_tracks`).
SPLIT_LAYOUT = ("mix", "system", "mic")

VOLUME_MAX = 150
_DEFAULT_VOLUME = {"mic": 100, "system": 70}


@dataclass
class Track:
    """One of the recording's sounds.

    `shift` moves its audio in time, and `start` and `end` are the part of
    it that is heard, all in the recording's own seconds: its audio is at
    `t - shift` at time `t`. Linked, it is the video's -- trimmed and cut
    with it, and none of the rest applies.
    """

    kind: str
    stream: int
    linked: bool = True
    muted: bool = False
    deleted: bool = False
    volume: int = 100
    shift: float = 0.0
    start: float = 0.0
    end: float = 0.0

    @property
    def heard(self) -> bool:
        return not (self.muted or self.deleted)

    def clip(self) -> tuple[float, float]:
        return self.start, self.end

    def state(self) -> tuple:
        return (self.linked, self.muted, self.deleted, self.volume,
                self.shift, self.start, self.end)


def whole_sound(duration: float) -> Track:
    """The recording's sound as it plays, which is its first."""
    return Track(SPLIT_LAYOUT[0], 0, end=duration)


class SoundTracks:
    """The microphone and the computer's sound, as the recording has them."""

    def __init__(self, count: int, duration: float):
        self.duration = duration
        self.tracks: list[Track] = []
        if count == len(SPLIT_LAYOUT):
            self.tracks = [
                Track("mic", SPLIT_LAYOUT.index("mic"), end=duration),
                Track("system", SPLIT_LAYOUT.index("system"), end=duration),
            ]

    def __bool__(self) -> bool:
        return bool(self.tracks)

    def __iter__(self):
        return iter(self.tracks)

    def of(self, kind: str) -> Track:
        return next(track for track in self.tracks if track.kind == kind)

    def split(self, track: Track) -> None:
        track.linked = False
        track.volume = _DEFAULT_VOLUME[track.kind]

    def link(self, track: Track) -> None:
        """Back with the video, as it was."""
        track.linked = True
        track.volume = 100
        track.shift, track.start, track.end = 0.0, 0.0, self.duration

    def slide(self, track: Track, shift: float) -> None:
        """Move the whole of it, kept inside the recording."""
        length = track.end - track.start
        start = max(0.0, min(self.duration - length, track.start + shift - track.shift))
        track.shift += start - track.start
        track.start, track.end = start, start + length

    def trim(self, track: Track, start: float | None = None, end: float | None = None) -> None:
        """Move an end of it, never past the other or the audio it has."""
        floor, ceiling = max(0.0, track.shift), min(self.duration, self.duration + track.shift)
        if start is not None:
            track.start = max(floor, min(start, track.end - 0.1))
        if end is not None:
            track.end = min(ceiling, max(end, track.start + 0.1))

    @property
    def edited(self) -> bool:
        """Whether the sound is no longer the file's mix."""
        return any(not t.linked or t.muted or t.deleted for t in self.tracks)

    def now(self) -> tuple:
        return tuple(track.state() for track in self.tracks)
