"""GIF's compression."""

from __future__ import annotations

_COLOURS = 256
_CLEAR = _COLOURS
_END = _CLEAR + 1
_FIRST_SIZE = 9
_MOST_CODES = 4096


def lzw(indexes: bytes) -> bytes:
    """`indexes` -- one byte each, all 256 in use -- as GIF's LZW code
    stream. Measured at 20-70 ms for 640x360, which is why the loop over
    them calls nothing of ours."""
    size = _FIRST_SIZE
    out = bytearray()
    bits, held = _CLEAR, size
    table: dict[int, int] = {}
    get = table.get
    following = _END + 1
    limit = 1 << size
    prefix = indexes[0]
    for index in memoryview(indexes)[1:]:
        key = prefix << 8 | index
        code = get(key)
        if code is not None:
            prefix = code
            continue
        bits |= prefix << held
        held += size
        while held >= 8:
            out.append(bits & 0xFF)
            bits >>= 8
            held -= 8
        if following < _MOST_CODES:
            table[key] = following
            if following == limit:
                size += 1
                limit <<= 1
            following += 1
        else:
            bits |= _CLEAR << held
            held += size
            table.clear()
            following = _END + 1
            size = _FIRST_SIZE
            limit = 1 << size
        prefix = index
    bits |= prefix << held
    # What a decoder has learned by now can be one code ahead of `size`.
    last_size = size + (following == limit and size < 12)
    return bytes(out + _ending(bits, held + size, last_size))


def _ending(bits: int, held: int, size: int) -> bytes:
    """What is held, and the code that says there is no more."""
    bits |= _END << held
    return bits.to_bytes((held + size + 7) // 8, "little")
