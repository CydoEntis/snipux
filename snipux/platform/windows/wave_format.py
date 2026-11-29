"""`WAVEFORMATEX`: how Windows says what its samples look like."""

from __future__ import annotations

import ctypes

from ..base.sound import SoundFormat
from .com import GUID, guid

_TAG_PCM = 0x0001
_TAG_FLOAT = 0x0003
_TAG_EXTENSIBLE = 0xFFFE

# KSDATAFORMAT_SUBTYPE_PCM and _IEEE_FLOAT (ksmedia.h): the tags above, as
# the GUIDs an extensible format names them by.
SUBTYPE_PCM = "{00000001-0000-0010-8000-00AA00389B71}"
SUBTYPE_FLOAT = "{00000003-0000-0010-8000-00AA00389B71}"

_EXTENSIBLE_EXTRA_BYTES = 22


class WaveFormat(ctypes.Structure):
    """`WAVEFORMATEX` (mmreg.h), which is declared with one-byte packing:
    18 bytes, not the 20 natural alignment would give."""

    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [
        ("format_tag", ctypes.c_uint16),
        ("channels", ctypes.c_uint16),
        ("samples_per_sec", ctypes.c_uint32),
        ("avg_bytes_per_sec", ctypes.c_uint32),
        ("block_align", ctypes.c_uint16),
        ("bits_per_sample", ctypes.c_uint16),
        ("extra_bytes", ctypes.c_uint16),
    ]


class WaveFormatExtensible(ctypes.Structure):
    """`WAVEFORMATEXTENSIBLE` (mmreg.h): 40 bytes."""

    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [
        ("format", WaveFormat),
        ("valid_bits_per_sample", ctypes.c_uint16),
        ("channel_mask", ctypes.c_uint32),
        ("sub_format", GUID),
    ]


def read(pointer: ctypes.c_void_p) -> SoundFormat | None:
    """The format at `pointer`, or None if it is not PCM or float."""
    wave = ctypes.cast(pointer, ctypes.POINTER(WaveFormat))[0]
    tag, mask = wave.format_tag, 0
    if tag == _TAG_EXTENSIBLE:
        if wave.extra_bytes < _EXTENSIBLE_EXTRA_BYTES:
            return None
        extensible = ctypes.cast(pointer, ctypes.POINTER(WaveFormatExtensible))[0]
        tag, mask = _tag_of(extensible.sub_format), extensible.channel_mask
    if tag not in (_TAG_PCM, _TAG_FLOAT):
        return None
    found = SoundFormat(
        rate=wave.samples_per_sec, channels=wave.channels, bits=wave.bits_per_sample,
        is_float=tag == _TAG_FLOAT, channel_mask=mask,
    )
    return found if found.channels and found.frame_bytes == wave.block_align else None


def _tag_of(sub_format: GUID) -> int | None:
    for tag, literal in ((_TAG_PCM, SUBTYPE_PCM), (_TAG_FLOAT, SUBTYPE_FLOAT)):
        if bytes(sub_format) == bytes(guid(literal)):
            return tag
    return None


def build(wanted: SoundFormat) -> WaveFormat:
    """`wanted` as Windows takes it. Plain, so two channels at the most."""
    return WaveFormat(
        format_tag=_TAG_FLOAT if wanted.is_float else _TAG_PCM,
        channels=wanted.channels,
        samples_per_sec=wanted.rate,
        avg_bytes_per_sec=wanted.rate * wanted.frame_bytes,
        block_align=wanted.frame_bytes,
        bits_per_sample=wanted.bits,
        extra_bytes=0,
    )
