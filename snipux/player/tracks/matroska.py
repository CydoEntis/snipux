"""How many audio tracks a WebM holds, read from its elements.

GNOME's recordings are WebM, which is Matroska: elements of an ID and a
size, both written as EBML's variable-length numbers, nested. The tracks are
listed once, near the front, so nothing past them is read.
"""

from __future__ import annotations

MAGIC = b"\x1a\x45\xdf\xa3"

_SEGMENT = 0x18538067
_TRACKS = 0x1654AE6B
_TRACK_ENTRY = 0xAE
_TRACK_TYPE = 0x83
_AUDIO = 2


def audio_track_count(file, size: int) -> int:
    """The audio tracks listed in the open `file`, `size` bytes long; 0
    where none are, or the file is not one this can read."""
    try:
        segment = _child(file, 0, size, _SEGMENT)
        tracks = segment and _child(file, *segment, _TRACKS)
        if not tracks:
            return 0
        return sum(
            1 for ident, start, end in _elements(file, *tracks)
            if ident == _TRACK_ENTRY and _track_type(file, start, end) == _AUDIO
        )
    except ValueError:
        return 0


def _child(file, start: int, end: int, wanted: int) -> tuple[int, int] | None:
    for ident, body, body_end in _elements(file, start, end):
        if ident == wanted:
            return body, body_end
    return None


def _track_type(file, start: int, end: int) -> int | None:
    found = _child(file, start, end, _TRACK_TYPE)
    if found is None:
        return None
    body, body_end = found
    file.seek(body)
    return int.from_bytes(file.read(body_end - body), "big")


def _elements(file, start: int, end: int):
    """Each element between `start` and `end`: its ID and where its body
    begins and ends. One of unknown size -- a muxer that could not go back
    to write it -- runs to the end of its parent."""
    at = start
    while at < end:
        file.seek(at)
        ident, ident_length = _number(file, keep_marker=True)
        size, size_length = _number(file, keep_marker=False)
        body = at + ident_length + size_length
        unknown = size == (1 << (7 * size_length)) - 1
        body_end = end if unknown else min(end, body + size)
        yield ident, body, body_end
        at = body_end


def _number(file, *, keep_marker: bool) -> tuple[int, int]:
    """An EBML number at the file's position, and how many bytes it took:
    the first byte's leading zeros say how many follow. An ID keeps its
    marker bit, as IDs are written down; a size does not."""
    first = file.read(1)
    if not first or first[0] == 0:
        raise ValueError("not an EBML number")
    length = 9 - first[0].bit_length()
    rest = file.read(length - 1)
    if len(rest) != length - 1:
        raise ValueError("the file ends inside a number")
    value = int.from_bytes(first + rest, "big")
    if not keep_marker:
        value &= (1 << (7 * length)) - 1
    return value, length
