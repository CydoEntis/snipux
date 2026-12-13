"""One sound written to a WAV file as it is recorded.

The samples are written as they come, 32-bit float as the recorder takes
them, with the sizes in the header filled in on `close`. The standard
library's `wave` writes integer samples only, and converting every one in
Python would cost far more than writing them.
"""

from __future__ import annotations

import struct

from .convert import FRAME_BYTES, RATE
from .track import Chunk

_FLOAT = 3
_CHANNELS = 2
# The largest size a WAV can say. A longer recording plays on, as every
# reader takes a full size field to mean "to the end of the file".
_MOST_BYTES = 0xFFFFFFFF
_HEADER_BYTES = 44
# The most silence made at once.
_SILENCE_FRAMES = RATE


class WaveFile:
    """Written from the listening threads, a chunk at a time, under the
    mixer's lock, and opened by the first: a recording that never starts
    leaves nothing behind. Nothing here raises: a sound that cannot be
    written costs only its file, and `whole` says so."""

    def __init__(self, path: str):
        self.path = path
        self._file = None
        self._bytes = 0
        self._failed = False
        self._closed = False

    @property
    def whole(self) -> bool:
        """Whether every chunk was written and the file closed."""
        return self._closed and not self._failed

    def write(self, chunk: Chunk) -> None:
        if isinstance(chunk, int):
            while chunk > 0:
                frames = min(chunk, _SILENCE_FRAMES)
                self._put(bytes(frames * FRAME_BYTES))
                chunk -= frames
        else:
            self._put(chunk)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._failed or not self._opened():
            return
        try:
            self._file.seek(0)
            self._file.write(_header(self._bytes))
            self._file.close()
        except OSError as exc:
            self._fail(exc)

    def _put(self, data: bytes) -> None:
        if self._closed or self._failed or not self._opened():
            return
        try:
            self._file.write(data)
            self._bytes += len(data)
        except OSError as exc:
            self._fail(exc)

    def _opened(self) -> bool:
        if self._file is None:
            try:
                self._file = open(self.path, "wb")
                self._file.write(_header(0))
            except OSError as exc:
                self._fail(exc)
        return not self._failed

    def _fail(self, exc: OSError) -> None:
        print(f"Note: could not write the sound to {self.path}: {exc}")
        self._failed = True
        try:
            if self._file is not None:
                self._file.close()
        except OSError:
            pass


class WaveFeed:
    """What `SystemSound` hands its mix to when it goes to a file rather
    than to Qt's recorder: `SoundFeed`'s three calls, over a writer."""

    def __init__(self, writer):
        self._writer = writer

    def write(self, chunks: list[Chunk]) -> None:
        for chunk in chunks:
            self._writer.write(chunk)

    def drain(self, _seconds: float) -> bool:
        return True

    def close(self) -> None:
        self._writer.close()


def _header(data_bytes: int) -> bytes:
    """RIFF, then the format -- 48 kHz stereo float -- then the data's
    size; the data follows."""
    block = _CHANNELS * 4
    return struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF", min(_MOST_BYTES, data_bytes + _HEADER_BYTES - 8), b"WAVE",
        b"fmt ", 16, _FLOAT, _CHANNELS, RATE, RATE * block, block, 32,
        b"data", min(_MOST_BYTES, data_bytes),
    )
