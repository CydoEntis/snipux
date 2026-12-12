"""Sounds laid out in the same time, added together.

The recorder takes one sound, so where there are two -- the computer's and
the microphone -- they are mixed here, with the standard library's `array`,
on whichever listening thread brought the later of the two. Measured on a
desktop, ten milliseconds of both, loud enough to need clamping, took a
fifth of a millisecond: two per cent of one core, and none of the window's.
"""

from __future__ import annotations

import operator
import threading
from array import array
from collections import deque
from collections.abc import Callable

from .convert import FRAME_BYTES
from .track import Chunk
from .wave_file import WaveFile


class Mixer:
    """Each sound is a `SoundTrack`'s chunks, which run on from the first
    frame of the recording without a gap, so the nth frame of one is heard
    with the nth of the other. What every sound has reached is mixed and
    written on; the rest waits for the one behind. `apart`, where given,
    is each sound alone in a file of its own, frame for frame with the mix.

    Told from each listening thread and the window's, so every method holds
    the lock -- which also keeps what is written in order.
    """

    def __init__(
        self,
        count: int,
        write: Callable[[list[Chunk]], None],
        apart: list[WaveFile] | None = None,
    ):
        self._lock = threading.Lock()
        self._waiting: list[deque[Chunk]] = [deque() for _ in range(count)]
        self._write = write
        self._apart = apart or []

    def add(self, index: int, chunks: list[Chunk]) -> None:
        """More of sound `index`."""
        with self._lock:
            self._waiting[index].extend(chunk for chunk in chunks if _frames(chunk))
            self._write(self._mixed())

    def finish(self) -> None:
        """Mix the rest, the end of a sound that stopped short as silence,
        and close the files."""
        with self._lock:
            longest = max(sum(map(_frames, waiting)) for waiting in self._waiting)
            for waiting in self._waiting:
                short = longest - sum(map(_frames, waiting))
                if short:
                    waiting.append(short)
            self._write(self._mixed())
            for wave in self._apart:
                wave.close()

    def _mixed(self) -> list[Chunk]:
        mixed: list[Chunk] = []
        while all(self._waiting):
            frames = min(_frames(waiting[0]) for waiting in self._waiting)
            parts = [_take(waiting, frames) for waiting in self._waiting]
            for wave, part in zip(self._apart, parts):
                wave.write(part)
            mixed.append(_added(parts, frames))
        return mixed


def _frames(chunk: Chunk) -> int:
    return chunk if isinstance(chunk, int) else len(chunk) // FRAME_BYTES


def _take(waiting: deque[Chunk], frames: int) -> Chunk:
    """The first `frames` of what is waiting, leaving the rest."""
    head = waiting[0]
    if _frames(head) == frames:
        return waiting.popleft()
    if isinstance(head, int):
        waiting[0] = head - frames
        return frames
    waiting[0] = head[frames * FRAME_BYTES :]
    return head[: frames * FRAME_BYTES]


def _added(parts: list[Chunk], frames: int) -> Chunk:
    """The parts, each `frames` long, as one: silence where all are, and
    no arithmetic where only one is heard."""
    heard = [part for part in parts if isinstance(part, bytes)]
    if not heard:
        return frames
    if len(heard) == 1:
        return heard[0]
    total = array("f", heard[0])
    for part in heard[1:]:
        total = array("f", map(operator.add, total, array("f", part)))
    if max(total) > 1.0 or min(total) < -1.0:
        total = array("f", [min(1.0, max(-1.0, value)) for value in total])
    return total.tobytes()
