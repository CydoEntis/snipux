"""How loud the microphone being recorded is, for the recording bar's meter.

A second, read-only listener on the same device: the samples are measured
and dropped, never kept or written anywhere. Whatever stops it being read
leaves the meter flat, and has nothing to do with the recording itself.
"""

from __future__ import annotations

import math
from array import array

from PySide6.QtCore import QObject, QTimer, Signal

from snipux import log
from snipux.platform import microphones

READINGS = 6
_EVERY_MS = 100
# Quieter than this reads as silence.
_FLOOR_DB = -50.0
# Samples measured per reading; a peak needs no more.
_LOOKED_AT = 800


class MicLevel(QObject):
    """`changed` carries the last readings, 0 to 1 each, or None when the
    microphone cannot be read."""

    changed = Signal(object)

    def __init__(self):
        super().__init__()
        self._source = None
        self._stream = None
        self._kind = ""
        self._timer = QTimer(self)
        self._timer.setInterval(_EVERY_MS)
        self._timer.timeout.connect(self.read)
        self._readings: list[float] = []

    @property
    def is_listening(self) -> bool:
        return self._source is not None

    def start(self, device_id: str) -> None:
        """`device_id` as `platform.microphones` names it, or "" for the
        system's default."""
        self.stop()
        try:
            opened = _open(device_id)
        except Exception as exc:  # noqa: BLE001 - a meter must not end a recording
            log.note(f"Note: the microphone level cannot be read: {exc}")
            opened = None
        if opened is None:
            self.changed.emit(None)
            return
        self._source, self._stream, self._kind = opened
        self._readings = []
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        if self._source is not None:
            self._source.stop()
            self._source = None
        self._stream = None
        self._readings = []

    def read(self) -> None:
        if self._stream is None:
            return
        heard = bytes(self._stream.readAll())
        self._readings = [*self._readings, level_of(heard, self._kind)][-READINGS:]
        self.changed.emit(list(self._readings))


def level_of(samples: bytes, kind: str) -> float:
    """The loudest of `samples`, 0 to 1 on a decibel scale. `kind` is the
    `array` type they are in: "B", "h", "i" or "f"."""
    size = array(kind).itemsize
    values = array(kind, samples[: len(samples) - len(samples) % size])
    if not values:
        return 0.0
    step = max(1, len(values) // _LOOKED_AT)
    if kind == "B":
        peak = max(abs(value - 128) for value in values[::step]) / 128
    else:
        full = {"h": 32768.0, "i": 2147483648.0, "f": 1.0}[kind]
        peak = max(abs(value) for value in values[::step]) / full
    if peak <= 0:
        return 0.0
    return min(1.0, max(0.0, 1 - 20 * math.log10(peak) / _FLOOR_DB))


def _open(device_id: str):
    """(source, its stream, the sample type), or None."""
    # Imported here: QtMultimedia is slow to load, and only a recording with
    # a microphone needs it.
    from PySide6.QtMultimedia import QAudio, QAudioFormat, QAudioSource

    device = _device(device_id)
    if device is None:
        return None
    wanted = device.preferredFormat()
    formats = QAudioFormat.SampleFormat
    kind = {
        formats.UInt8: "B", formats.Int16: "h", formats.Int32: "i", formats.Float: "f",
    }.get(wanted.sampleFormat())
    if kind is None:
        return None
    source = QAudioSource(device, wanted)
    stream = source.start()
    if stream is None or source.error() != QAudio.Error.NoError:
        source.stop()
        return None
    return source, stream, kind


def _device(device_id: str):
    """Qt's device for `device_id`. None when it is not among them: another
    microphone's level would say the chosen one hears when it does not."""
    from PySide6.QtMultimedia import QMediaDevices

    if not device_id:
        default = QMediaDevices.defaultAudioInput()
        return None if default.isNull() else default
    name = next(
        (each.name for each in microphones.list_microphones() if each.id == device_id), ""
    )
    for device in QMediaDevices.audioInputs():
        if bytes(device.id()).decode(errors="replace") == device_id:
            return device
        if name and device.description() == name:
            return device
    return None
