"""Mending a block of bytes that some have been misread of: a logo in the
middle of a code covers as many as it was made to spare."""

from __future__ import annotations

from .message import Unreadable


def _all_powers() -> list[int]:
    powers = [1]
    while len(powers) < 255:
        doubled = powers[-1] << 1
        powers.append(doubled ^ 0x11D if doubled & 0x100 else doubled)
    return powers


_POWERS = _all_powers()
_LOGS = {value: power for power, value in enumerate(_POWERS)}


def mended(block: bytes | bytearray, check: int) -> bytes:
    """`block`, its last `check` bytes there to mend it by."""
    syndromes = _syndromes(block, check)
    if not any(syndromes):
        return bytes(block)
    locator = _locator(syndromes)
    last = len(block) - 1
    wrong = [
        place for place in range(len(block))
        if _evaluated(locator[::-1], _power(place - last)) == 0
    ]
    if len(wrong) != len(locator) - 1:
        raise Unreadable
    fixed = bytearray(block)
    for place, amount in zip(wrong, _amounts(syndromes, [last - place for place in wrong])):
        fixed[place] ^= amount
    if any(_syndromes(fixed, check)):
        raise Unreadable
    return bytes(fixed)


def _syndromes(block, check: int) -> list[int]:
    """All zero for a block that is as it was written."""
    return [_evaluated(block, _power(each)) for each in range(check)]


def _power(exponent: int) -> int:
    return _POWERS[exponent % 255]


def _times(one: int, two: int) -> int:
    return _POWERS[(_LOGS[one] + _LOGS[two]) % 255] if one and two else 0


def _over(one: int, two: int) -> int:
    return _POWERS[(_LOGS[one] - _LOGS[two]) % 255] if one else 0


def _evaluated(polynomial, at: int) -> int:
    """Highest power first."""
    value = 0
    for coefficient in polynomial:
        value = _times(value, at) ^ coefficient
    return value


def _locator(syndromes: list[int]) -> list[int]:
    """Berlekamp-Massey's: lowest power first, zero where a byte is wrong."""
    current, before, length, gap, last = [1], [1], 0, 1, 1
    for step, syndrome in enumerate(syndromes):
        off = syndrome
        for back in range(1, min(length, len(current) - 1) + 1):
            off ^= _times(current[back], syndromes[step - back])
        if off == 0:
            gap += 1
            continue
        scale = _over(off, last)
        corrected = _sum(current, [0] * gap + [_times(scale, each) for each in before])
        if 2 * length <= step:
            before, last, length, gap = current, off, step + 1 - length, 1
        else:
            gap += 1
        current = corrected
    while len(current) > 1 and current[-1] == 0:
        current.pop()
    return current


def _sum(one: list[int], two: list[int]) -> list[int]:
    longest = max(len(one), len(two))
    padded = [each + [0] * (longest - len(each)) for each in (one, two)]
    return [a ^ b for a, b in zip(*padded)]


def _amounts(syndromes: list[int], powers: list[int]) -> list[int]:
    """How much each byte is off by: one linear equation to a syndrome, in as
    many unknowns as there are bytes wrong."""
    count = len(powers)
    rows = [
        [_power(power * each) for power in powers] + [syndromes[each]]
        for each in range(count)
    ]
    for place in range(count):
        pivot = next((row for row in range(place, count) if rows[row][place]), None)
        if pivot is None:
            raise Unreadable
        rows[place], rows[pivot] = rows[pivot], rows[place]
        rows[place] = [_over(value, rows[place][place]) for value in rows[place]]
        for other in range(count):
            by = rows[other][place]
            if other != place and by:
                rows[other] = [a ^ _times(by, b) for a, b in zip(rows[other], rows[place])]
    return [row[-1] for row in rows]
