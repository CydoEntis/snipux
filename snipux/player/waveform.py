"""The waveform's peaks, decoded once when a file opens."""

from __future__ import annotations

from array import array
from pathlib import Path

from PyQt6.QtCore import QObject, QUrl, pyqtSignal
from PyQt6.QtMultimedia import QAudioDecoder, QAudioFormat


def loudest(raw: bytes) -> float | None:
    """The largest swing, either way, among the float samples in `raw`, or
    None if `raw` is not a whole number of them.

    `array` reads the samples and finds both extremes in C. This was a
    Python expression evaluated once per sample -- 8,000 a second of
    audio -- on the UI thread; measured at 36 microseconds a buffer
    against 16 this way. `array` is native-endian, which is also what a
    `QAudioBuffer` of floats is.
    """
    if not raw or len(raw) % 4:
        return None
    samples = array("f", raw)
    return max(max(samples), -min(samples))


class WaveformProbe(QObject):
    """Decodes a file's audio down to `bars` peak values in 0..1.

    Forces the decoder to mono float at a low sample rate: the waveform is
    120 bars tall-or-short, so decoding at the source's 44.1kHz stereo would
    read forty times the data to answer the same question, and the mixdown
    Qt does for us is exactly the one a single-row waveform wants.

    Emits an empty list when the file has no audio track or the decode
    fails, which the rail reads as "hide the band" rather than "draw a flat
    line" -- a flat line looks like silence, and silence is not the same
    fact as no audio at all.
    """

    ready = pyqtSignal(list)

    _SAMPLE_RATE = 8000

    def __init__(self, path: Path, duration_s: float, bars: int, parent=None):
        super().__init__(parent)
        self._duration_s = max(duration_s, 0.001)
        self._bars = bars
        self._peaks: list[tuple[float, float]] = []
        self._done = False

        audio_format = QAudioFormat()
        audio_format.setSampleFormat(QAudioFormat.SampleFormat.Float)
        audio_format.setSampleRate(self._SAMPLE_RATE)
        audio_format.setChannelCount(1)

        self._decoder = QAudioDecoder(self)
        self._decoder.setAudioFormat(audio_format)
        self._decoder.bufferReady.connect(self._drain)
        self._decoder.finished.connect(self._emit)
        self._decoder.error.connect(self._on_error)
        self._decoder.setSource(QUrl.fromLocalFile(str(path)))
        self._decoder.start()

    def _drain(self) -> None:
        while self._decoder.bufferAvailable():
            buffer = self._decoder.read()
            frames = buffer.frameCount()
            if frames <= 0:
                continue
            peak = loudest(buffer.constData().asstring(buffer.byteCount()))
            if peak is None:
                continue
            start_s = buffer.startTime() / 1_000_000
            self._peaks.append((start_s, peak))

    def _on_error(self, *_reason) -> None:
        self._emit(empty=True)

    def _emit(self, empty: bool = False) -> None:
        if self._done:
            return
        self._done = True
        self._decoder.stop()
        self.ready.emit([] if empty else self._bucket())

    def _bucket(self) -> list[float]:
        """Fold the per-buffer peaks into exactly `bars` values.

        The decoder hands back a few hundred short buffers (measured: 259
        over six seconds), so bucketing by time gives every bar several
        samples to take a maximum over. Normalised against the loudest bar
        rather than 1.0 -- a quiet recording should still show a shape.
        """
        if not self._peaks:
            return []
        buckets = [0.0] * self._bars
        for start_s, peak in self._peaks:
            index = int(start_s / self._duration_s * self._bars)
            index = max(0, min(self._bars - 1, index))
            buckets[index] = max(buckets[index], peak)
        loudest = max(buckets)
        if loudest <= 0:
            return []
        return [value / loudest for value in buckets]
