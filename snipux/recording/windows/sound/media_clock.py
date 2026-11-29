"""The recording's own time: none before its first frame, none while paused."""

from __future__ import annotations

from dataclasses import dataclass

_FOREVER = float("inf")


@dataclass
class _Pause:
    start: float
    end: float = _FOREVER


class MediaClock:
    """Turns a moment into a place in the recording.

    Moments are `time.perf_counter`'s, in seconds. The picture leaves its
    paused stretches out frame by frame, so it is the picture that says how
    long one was (`resume`), and the sound leaves out the same.
    """

    def __init__(self):
        self._origin: float | None = None
        self._pauses: list[_Pause] = []

    @property
    def is_paused(self) -> bool:
        return bool(self._pauses) and self._pauses[-1].end == _FOREVER

    def begin(self, at: float) -> None:
        if self._origin is None:
            self._origin = at

    def pause(self, at: float) -> None:
        if not self.is_paused:
            self._pauses.append(_Pause(max(at, self._last_end())))

    def resume(self, seconds_out: float) -> None:
        """End the pause, `seconds_out` after it began."""
        if self.is_paused:
            pause = self._pauses[-1]
            pause.end = pause.start + max(0.0, seconds_out)

    def seconds_in(self, at: float) -> float:
        """How far into the recording `at` is."""
        if self._origin is None or at <= self._origin:
            return 0.0
        out = sum(
            max(0.0, min(at, pause.end) - max(self._origin, pause.start))
            for pause in self._pauses
        )
        return at - self._origin - out

    def kept(self, start: float, end: float) -> list[tuple[float, float]]:
        """The parts of `start`..`end` that are in the recording."""
        if self._origin is None:
            return []
        parts, at = [], max(start, self._origin)
        for pause in self._pauses:
            if pause.end <= at:
                continue
            if at < min(pause.start, end):
                parts.append((at, min(pause.start, end)))
            at = pause.end
        if at < end:
            parts.append((at, end))
        return parts

    def _last_end(self) -> float:
        return self._pauses[-1].end if self._pauses else 0.0
