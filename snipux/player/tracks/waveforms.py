"""Each sound's own waveform, decoded by the system ffmpeg.

Qt's decoder plays the file's first track, which is the mix; one sound
alone can only be asked of ffmpeg, so without one the sounds keep a single
row and a single waveform.
"""

from __future__ import annotations

from array import array
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from ..reading import Reading
from .model import Track

_SAMPLE_RATE = 8000


def bucketed(raw: bytes, bars: int) -> list[float]:
    """`raw`, mono float samples, as `bars` peaks in 0..1 against the
    loudest; empty where it is silent or is not samples."""
    if not raw or len(raw) % 4 or bars < 1:
        return []
    samples = array("f", raw)
    step = max(1, len(samples) // bars)
    # The extremes of each stretch are found in C: minutes of sound are
    # millions of samples.
    stretches = (samples[start:start + step] for start in range(0, step * bars, step))
    peaks = [max(max(each), -min(each)) if each else 0.0 for each in stretches]
    loudest = max(peaks)
    return [peak / loudest for peak in peaks] if loudest > 0 else []


def arguments(path: Path, track: Track) -> list[str]:
    return [
        "-v", "error", "-nostdin", "-i", str(path), "-map", f"0:a:{track.stream}",
        "-ac", "1", "-ar", str(_SAMPLE_RATE), "-f", "f32le", "-",
    ]


class TrackWaveforms(QObject):
    """One ffmpeg for each sound, started together."""

    ready = Signal(str, list)

    def __init__(self, binary: str, path: Path, tracks: list[Track], bars: int,
                 parent: QObject | None = None):
        super().__init__(parent)
        self._readings = [
            Reading(
                [[binary, *arguments(path, track)]],
                lambda wrote, kind=track.kind: (kind, bucketed(wrote[0], bars)),
            )
            for track in tracks
        ]
        for reading in self._readings:
            reading.done.connect(self._on_read)
            reading.start()

    def _on_read(self, heard: tuple[str, list]) -> None:
        self.ready.emit(*heard)

    def drop(self) -> None:
        for reading in self._readings:
            reading.drop()
