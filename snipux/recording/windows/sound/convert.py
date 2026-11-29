"""Whatever a device mixes at, as 48 kHz stereo 32-bit float.

Nearly every device already is that, and is passed through untouched. The
rest is the standard library's `array`: ten milliseconds take 0.2 ms at
44.1 kHz stereo and 0.6 at 44.1 kHz with six channels all playing.
"""

from __future__ import annotations

from array import array
from collections.abc import Callable

from snipux.platform.base.sound import SoundFormat, SoundLost

RATE = 48000
FRAME_BYTES = 8

_HALF_POWER = 0.7071
# WAVEFORMATEXTENSIBLE's speaker bits in the order their channels come, and
# how much of each is heard left and right. Subwoofers are left out, as
# every downmix leaves them out.
_SPEAKERS = [
    (0x1, 1.0, 0.0),  # front left
    (0x2, 0.0, 1.0),  # front right
    (0x4, _HALF_POWER, _HALF_POWER),  # front centre
    (0x8, 0.0, 0.0),  # subwoofer
    (0x10, _HALF_POWER, 0.0),  # back left
    (0x20, 0.0, _HALF_POWER),  # back right
    (0x40, _HALF_POWER, 0.0),  # front left of centre
    (0x80, 0.0, _HALF_POWER),  # front right of centre
    (0x100, _HALF_POWER, _HALF_POWER),  # back centre
    (0x200, _HALF_POWER, 0.0),  # side left
    (0x400, 0.0, _HALF_POWER),  # side right
]
# The layouts Windows means by a plain channel count: 4.0, 5.1 and 7.1.
_USUAL_MASKS = {1: 0x4, 2: 0x3, 4: 0x33, 6: 0x3F, 8: 0x63F}


def converter(source: SoundFormat) -> Callable[[bytes], bytes]:
    """What turns `source`'s samples into the recording's. It remembers
    where it was between calls, so each stretch of sound needs its own."""
    decode = _decoder(source)
    if source.channels == 2 and source.rate == RATE:
        return lambda data: decode(data).tobytes()
    gains = _gains(source)
    resample = _Resampler(source.rate)

    def convert(data: bytes) -> bytes:
        left, right = _mixed(decode(data), source.channels, gains)
        return _interleaved(resample(0, left), resample(1, right))

    return convert


def _decoder(source: SoundFormat) -> Callable[[bytes], array]:
    if source.is_float and source.bits == 32:
        return lambda data: array("f", data)
    decoders = {16: _from_16, 24: _from_24, 32: _from_32}
    if source.is_float or source.bits not in decoders:
        raise SoundLost(f"cannot read {source.bits}-bit sound")
    return decoders[source.bits]


def _from_16(data: bytes) -> array:
    return array("f", [value / 0x8000 for value in array("h", data)])


def _from_24(data: bytes) -> array:
    padded = bytearray(len(data) // 3 * 4)
    for byte in range(3):
        padded[byte + 1 :: 4] = data[byte::3]
    return _from_32(bytes(padded))


def _from_32(data: bytes) -> array:
    return array("f", [value / 0x80000000 for value in array("i", data)])


def _gains(source: SoundFormat) -> list[tuple[float, float]]:
    """How much of each channel goes left and right."""
    if source.channels == 1:
        return [(1.0, 1.0)]
    mask = source.channel_mask or _USUAL_MASKS.get(source.channels, 0x3)
    gains = [(left, right) for bit, left, right in _SPEAKERS if mask & bit]
    gains = gains[: source.channels]
    return gains + [(0.0, 0.0)] * (source.channels - len(gains))


def _mixed(samples: array, channels: int, gains: list[tuple[float, float]]):
    columns = [samples[index::channels] for index in range(channels)]
    return tuple(
        _summed([(column, gain[side]) for column, gain in zip(columns, gains)])
        for side in (0, 1)
    )


def _summed(parts: list[tuple[array, float]]):
    # Stereo played on a surround device leaves most channels empty, and
    # `any` finds that out far faster than adding them would take.
    heard = [(column, gain) for column, gain in parts if gain and any(column)]
    if not heard:
        return array("f", bytes(4 * len(parts[0][0])))
    if len(heard) == 1 and heard[0][1] == 1.0:
        return heard[0][0]
    total = [0.0] * len(heard[0][0])
    for column, gain in heard:
        total = [sum_ + gain * value for sum_, value in zip(total, column)]
    return array("f", [min(1.0, max(-1.0, value)) for value in total])


def _interleaved(left, right) -> bytes:
    both = array("f", bytes(4 * 2 * len(left)))
    both[0::2] = left
    both[1::2] = right
    return both.tobytes()


class _Resampler:
    """Straight lines between samples: only for a device Windows itself
    would not convert. Carries each channel's last sample and how far past
    it the next one falls."""

    def __init__(self, rate: int):
        self._step = rate / RATE
        self._last = [0.0, 0.0]
        self._offset = [1.0, 1.0]

    def __call__(self, channel: int, samples: array) -> array:
        if self._step == 1.0 or not len(samples):
            return samples
        points = [self._last[channel], *samples]
        start, step, last = self._offset[channel], self._step, len(points) - 1
        count = max(0, int((last - start) / step) + 1) if start <= last else 0
        places = [start + index * step for index in range(count)]
        # The point after the last is asked for with a weight of nothing.
        points.append(points[-1])
        made = array("f", [
            points[int(place)] + (points[int(place) + 1] - points[int(place)]) * (place % 1)
            for place in places
        ])
        self._last[channel] = samples[-1]
        self._offset[channel] = start + count * step - last
        return made
