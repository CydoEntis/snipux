"""Each sound's own waveform, decoded by the system ffmpeg.

Qt's decoder plays the file's first track, which is the mix; one sound
alone can only be asked of ffmpeg, so without one the sounds keep a single
row and a single waveform.
"""

from __future__ import annotations

from array import array
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, Signal

from ... import hostenv
from .model import Track

_SAMPLE_RATE = 8000


def bucketed(raw: bytes, bars: int) -> list[float]:
    """`raw`, mono float samples, as `bars` peaks in 0..1 against the
    loudest; empty where it is silent or is not samples."""
    if not raw or len(raw) % 4 or bars < 1:
        return []
    samples = array("f", raw)
    step = max(1, len(samples) // bars)
    peaks = [
        max((abs(value) for value in samples[start:start + step]), default=0.0)
        for start in range(0, step * bars, step)
    ]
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
        self._bars = bars
        self._processes: dict[str, QProcess] = {}
        for track in tracks:
            process = QProcess(self)
            hostenv.apply_to_qprocess(process)
            process.finished.connect(lambda *_, kind=track.kind: self._done(kind))
            self._processes[track.kind] = process
            process.start(binary, arguments(path, track))

    def _done(self, kind: str) -> None:
        process = self._processes[kind]
        self.ready.emit(kind, bucketed(bytes(process.readAllStandardOutput()), self._bars))

    def drop(self) -> None:
        for process in self._processes.values():
            process.blockSignals(True)
            process.kill()
        self._processes.clear()
