"""What a code's bytes say."""

from __future__ import annotations

_ALPHANUMERIC = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:"
_END, _NUMBERS, _LETTERS, _JOINED, _BYTES, _FNC1, _ENCODING, _KANJI, _FNC1_SECOND = (
    0, 1, 2, 3, 4, 5, 7, 8, 9
)
# Mode -> how many bits say how much of it there is, in versions up to 9, up
# to 26 and up to 40.
_COUNT_BITS = {
    _NUMBERS: (10, 12, 14), _LETTERS: (9, 11, 13), _BYTES: (8, 16, 16), _KANJI: (8, 10, 12),
}
# What byte segments say they are written in, where they do.
_ENCODINGS = {3: "latin-1", 20: "shift_jis", 25: "utf-16-be", 26: "utf-8", 29: "gb18030"}


class Unreadable(Exception):
    """Not a code, or one too far gone."""


class _Bits:
    def __init__(self, data: bytes):
        self._value = int.from_bytes(data, "big")
        self.left = len(data) * 8

    def take(self, count: int) -> int:
        if count > self.left:
            raise Unreadable
        self.left -= count
        return self._value >> self.left & (1 << count) - 1


def message_in(data: bytes, version: int) -> str:
    bits, said, encoding = _Bits(data), "", None
    size = 0 if version <= 9 else 1 if version <= 26 else 2
    while bits.left >= 4:
        mode = bits.take(4)
        if mode == _END:
            break
        if mode == _ENCODING:
            encoding = _ENCODINGS.get(_which_encoding(bits))
        elif mode == _JOINED:
            bits.take(16)
        elif mode == _FNC1_SECOND:
            bits.take(8)
        elif mode in _COUNT_BITS:
            count = bits.take(_COUNT_BITS[mode][size])
            said += _segment(bits, mode, count, encoding)
        elif mode != _FNC1:
            raise Unreadable
    return said


def _segment(bits: _Bits, mode: int, count: int, encoding: str | None) -> str:
    if mode == _NUMBERS:
        return _numbers(bits, count)
    if mode == _LETTERS:
        return _letters(bits, count)
    if mode == _KANJI:
        return _kanji(bits, count)
    return _decoded(bytes(bits.take(8) for _ in range(count)), encoding)


def _which_encoding(bits: _Bits) -> int:
    first = bits.take(8)
    if first < 0x80:
        return first
    if first < 0xC0:
        return (first & 0x3F) << 8 | bits.take(8)
    return (first & 0x1F) << 16 | bits.take(16)


def _numbers(bits: _Bits, count: int) -> str:
    said = ""
    while count:
        digits = min(count, 3)
        said += f"{bits.take((4, 7, 10)[digits - 1]):0{digits}d}"
        count -= digits
    return said


def _letters(bits: _Bits, count: int) -> str:
    said = ""
    while count:
        together = min(count, 2)
        value = bits.take((6, 11)[together - 1])
        places = [value] if together == 1 else list(divmod(value, 45))
        if max(places) >= 45:
            raise Unreadable
        said += "".join(_ALPHANUMERIC[place] for place in places)
        count -= together
    return said


def _kanji(bits: _Bits, count: int) -> str:
    written = bytearray()
    for _ in range(count):
        high, low = divmod(bits.take(13), 0xC0)
        value = (high << 8 | low) + 0x8140
        written += (value if value < 0xA000 else value + 0x4000).to_bytes(2, "big")
    return _decoded(bytes(written), "shift_jis")


def _decoded(written: bytes, encoding: str | None) -> str:
    """Nearly every code is UTF-8, whatever the standard says of those that do
    not say."""
    for each in (encoding, "utf-8"):
        if each is None:
            continue
        try:
            return written.decode(each)
        except UnicodeDecodeError:
            continue
    return written.decode("latin-1")
