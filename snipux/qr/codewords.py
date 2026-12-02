"""The bytes a code's modules are, in order and mended."""

from __future__ import annotations

from .blocks import blocks
from .grid import Modules
from .layout import data_places
from .message import Unreadable
from .reedsolomon import mended

_MASKS = (
    lambda r, c: (r + c) % 2,
    lambda r, c: r % 2,
    lambda r, c: c % 3,
    lambda r, c: (r + c) % 3,
    lambda r, c: (r // 2 + c // 3) % 2,
    lambda r, c: r * c % 2 + r * c % 3,
    lambda r, c: (r * c % 2 + r * c % 3) % 2,
    lambda r, c: ((r + c) % 2 + r * c % 3) % 2,
)
_FORMAT_XOR, _FORMAT_DIVISOR = 0x5412, 0x537
# More wrong bits than this in both copies of it, and it is not a format.
_MOST_WRONG = 3
_LEVELS = {1: "L", 0: "M", 3: "Q", 2: "H"}


def data_in(modules: Modules) -> tuple[bytes, int]:
    """Its data, and its version, which says how some of it is written."""
    version = (len(modules) - 17) // 4
    level, mask = _format(modules)
    sent = _in_order(modules, version, _MASKS[mask])
    shapes = blocks(version, level)
    data = bytearray()
    for block, (length, check) in zip(_dealt(sent, shapes), shapes):
        data += mended(block, check)[:length]
    return bytes(data), version


def _format(modules: Modules) -> tuple[str, int]:
    last = len(modules) - 1
    beside = [(8, c) for c in (0, 1, 2, 3, 4, 5, 7, 8)] + [(7, 8)]
    beside += [(r, 8) for r in (5, 4, 3, 2, 1, 0)]
    apart = [(last - r, 8) for r in range(7)] + [(8, last - 7 + c) for c in range(8)]
    wrong, said = min(
        ((_bits(modules, places) ^ _encoded(value)).bit_count(), value)
        for places in (beside, apart)
        for value in range(32)
    )
    if wrong > _MOST_WRONG:
        raise Unreadable
    return _LEVELS[said >> 3], said & 7


def _bits(modules: Modules, places: list[tuple[int, int]]) -> int:
    value = 0
    for row, column in places:
        value = value << 1 | modules[row][column]
    return value


def _encoded(value: int) -> int:
    rest = value << 10
    for bit in range(14, 9, -1):
        if rest >> bit & 1:
            rest ^= _FORMAT_DIVISOR << (bit - 10)
    return (value << 10 | rest) ^ _FORMAT_XOR


def _in_order(modules: Modules, version: int, mask) -> bytes:
    sent, value, count = bytearray(), 0, 0
    for row, column in data_places(len(modules), version):
        value = value << 1 | (modules[row][column] ^ (mask(row, column) == 0))
        count += 1
        if count == 8:
            sent.append(value)
            value = count = 0
    return bytes(sent)


def _dealt(sent: bytes, shapes: list[tuple[int, int]]) -> list[bytearray]:
    """A byte was taken from each block in turn: first the data, of which the
    later blocks may have one more, then the check bytes."""
    dealt = [bytearray() for _shape in shapes]
    incoming = iter(sent)
    for part in (0, 1):
        for place in range(max(shape[part] for shape in shapes)):
            for block, shape in zip(dealt, shapes):
                if place < shape[part]:
                    block.append(next(incoming))
    return dealt
