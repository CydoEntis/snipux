"""How many audio tracks a recording holds, read from its boxes -- or, for
a WebM, from its elements (`matroska.py`).

Read here rather than asked of a decoder: Qt will not say what is in a
track without playing it, and ffmpeg is optional, so this is the one answer
that needs neither.
"""

from __future__ import annotations

import struct
from pathlib import Path

from . import matroska

_HEADER = 8
# Boxes that hold other boxes, on the way from the top of the file to a
# track's handler.
_CONTAINERS = {b"moov", b"trak", b"mdia"}


def audio_track_count(path: Path) -> int:
    """The audio tracks in `path`, or 0 for a file that has none, is neither
    an MP4 nor a WebM, or cannot be read."""
    try:
        with open(path, "rb") as file:
            size = file.seek(0, 2)
            file.seek(0)
            if file.read(len(matroska.MAGIC)) == matroska.MAGIC:
                return matroska.audio_track_count(file, size)
            return sum(1 for kind in _handlers(file, 0, size) if kind == b"soun")
    except (OSError, struct.error):
        return 0


def _handlers(file, start: int, end: int):
    """Each track's handler type, in the boxes between `start` and `end`."""
    at = start
    while at + _HEADER <= end:
        file.seek(at)
        size, kind = struct.unpack(">I4s", file.read(_HEADER))
        header = _HEADER
        if size == 1:
            size = struct.unpack(">Q", file.read(8))[0]
            header += 8
        elif size == 0:
            size = end - at
        if size < header:
            return
        if kind == b"hdlr":
            # Version and flags, a reserved word, then the type.
            yield file.read(12)[8:12]
        elif kind in _CONTAINERS:
            yield from _handlers(file, at + header, min(end, at + size))
        at += size
