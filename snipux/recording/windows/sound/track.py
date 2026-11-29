"""The recording's sound, laid out in the recording's time.

Qt's recorder counts samples and nothing else: the first one it is given
plays with the first frame and each one follows the last, whatever time it
came at (measured on Qt 6.12). So every moment of the recording has to be
there, heard or silent, and none of the paused ones.
"""

from __future__ import annotations

import threading

from .convert import FRAME_BYTES, RATE
from .media_clock import MediaClock

# A stretch of sound, or how many frames of silence. A silence is a number
# because it can be as long as the computer was asleep.
Chunk = bytes | int

# How far sound may drift from the clock before it is put back. Under what
# anyone can see against a picture, over what the timestamps wobble by.
_TOLERANCE_FRAMES = RATE * 40 // 1000


class SoundTrack:
    """Told from three threads -- the one listening, the one the frames come
    through and the window's -- so every method holds the lock."""

    def __init__(self):
        self._lock = threading.Lock()
        self._clock = MediaClock()
        self._written = 0
        # Whether the last thing written was heard, so the next belongs
        # straight after it.
        self._flowing = False
        self._closed = False

    def begin(self, at: float) -> None:
        """The recording's first frame was at `at`."""
        with self._lock:
            self._clock.begin(at)

    def pause(self, at: float) -> None:
        with self._lock:
            self._clock.pause(at)

    def resume(self, seconds_out: float) -> None:
        with self._lock:
            self._clock.resume(seconds_out)

    def add(self, at: float, pcm: bytes) -> list[Chunk]:
        """What to write for `pcm`, first heard at `at`."""
        with self._lock:
            if self._closed:
                return []
            end = at + len(pcm) / FRAME_BYTES / RATE
            chunks: list[Chunk] = []
            for start, stop in self._clock.kept(at, end):
                first, last = round((start - at) * RATE), round((stop - at) * RATE)
                chunks += self._place(
                    round(self._clock.seconds_in(start) * RATE),
                    pcm[first * FRAME_BYTES : last * FRAME_BYTES],
                )
            return chunks

    def silence_until(self, at: float) -> list[Chunk]:
        """What to write if nothing is heard before `at`."""
        with self._lock:
            return self._silence_until(at)

    def finish(self, at: float) -> list[Chunk]:
        """The end: what is missing up to `at`, and nothing after it."""
        with self._lock:
            rest = self._silence_until(at)
            self._closed = True
            return rest

    def _silence_until(self, at: float) -> list[Chunk]:
        if self._closed:
            return []
        missing = round(self._clock.seconds_in(at) * RATE) - self._written
        if missing <= 0:
            return []
        self._flowing = False
        self._written += missing
        return [missing]

    def _place(self, position: int, pcm: bytes) -> list[Chunk]:
        chunks: list[Chunk] = []
        late = position - self._written
        if abs(late) <= (_TOLERANCE_FRAMES if self._flowing else 0):
            late = 0
        if late < 0:
            pcm = pcm[-late * FRAME_BYTES :]
        elif late > 0:
            chunks.append(late)
        if pcm:
            chunks.append(pcm)
        self._flowing = bool(pcm)
        self._written += max(0, late) + len(pcm) // FRAME_BYTES
        return chunks
