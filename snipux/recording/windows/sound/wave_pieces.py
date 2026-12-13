"""One sound written as a row of WAV files of the same length, so the oldest
can be deleted while the newest is still being written -- an instant replay
keeps minutes, and runs for hours."""

from __future__ import annotations

import threading
from pathlib import Path

from .convert import FRAME_BYTES, RATE
from .track import Chunk
from .wave_file import WaveFile


def _frames(chunk: Chunk) -> int:
    return chunk if isinstance(chunk, int) else len(chunk) // FRAME_BYTES


def _split(chunk: Chunk, frames: int) -> tuple[Chunk, Chunk]:
    """The first `frames` of `chunk`, and the rest."""
    if isinstance(chunk, int):
        return min(chunk, frames), max(0, chunk - frames)
    cut = frames * FRAME_BYTES
    return chunk[:cut], chunk[cut:]


class WavePieces:
    """Piece `n` holds the sound from `n * piece_seconds` on, in the time
    of the sound itself. What `SystemSound` writes into, in place of one
    `WaveFile`: written under the mixer's lock from the listening threads,
    and asked about and trimmed from the replay's own thread."""

    def __init__(self, stem: str, piece_seconds: float):
        self._stem = stem
        self.piece_seconds = piece_seconds
        self._piece_frames = max(1, round(piece_seconds * RATE))
        self._lock = threading.Lock()
        self._pieces: dict[int, WaveFile] = {}
        self._count = 0
        self._room = 0
        self._closed = False

    @property
    def whole(self) -> bool:
        with self._lock:
            return self._closed and all(piece.whole for piece in self._pieces.values())

    def write(self, chunk: Chunk) -> None:
        with self._lock:
            while _frames(chunk) > 0 and not self._closed:
                if self._room == 0:
                    self._open_next()
                head, chunk = _split(chunk, self._room)
                self._pieces[self._count - 1].write(head)
                self._room -= _frames(head)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            for piece in self._pieces.values():
                piece.close()

    def stretches(self, start: float, end: float) -> list[tuple[Path, float, float]]:
        """`start`..`end` seconds of the sound, as (file, from, to) seconds
        into each file that holds part of it, in order."""
        found = []
        with self._lock:
            for index, piece in sorted(self._pieces.items()):
                begins = index * self.piece_seconds
                within = (max(start, begins) - begins, min(end, begins + self.piece_seconds) - begins)
                if within[1] > within[0]:
                    found.append((Path(piece.path), within[0], within[1]))
        return found

    def drop_before(self, seconds: float) -> None:
        """Delete every finished piece that ends before `seconds`."""
        with self._lock:
            for index in [i for i in self._pieces if (i + 1) * self.piece_seconds <= seconds]:
                if index == self._count - 1 and not self._closed:
                    continue
                Path(self._pieces.pop(index).path).unlink(missing_ok=True)

    def remove_all(self) -> None:
        with self._lock:
            for piece in self._pieces.values():
                piece.close()
                Path(piece.path).unlink(missing_ok=True)
            self._pieces.clear()

    def _open_next(self) -> None:
        if self._count:
            self._pieces[self._count - 1].close()
        self._pieces[self._count] = WaveFile(f"{self._stem}.{self._count:05d}.wav")
        self._count += 1
        self._room = self._piece_frames
