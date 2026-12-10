"""How loud a recording is, window by window, decoded by Qt.

QtMultimedia's own decoder, so no ffmpeg is needed, and only when silence is
asked for: imported then, not when the window opens. It decodes on a thread
of its own and hands buffers over by signal, so the window goes on painting
while a long recording is read.
"""

from __future__ import annotations

import math
import operator
from array import array
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal

from .finding import Loudness, decibels
from ...i18n import tr

# Mono, and slow: speech is loud or quiet over tens of milliseconds, which
# 8,000 samples a second measures as well as 48,000 do, at a sixth of the
# reading. The waveform's probe decodes at the same rate for the same reason.
_RATE = 8000
WINDOW_S = 0.02
_WINDOW = round(_RATE * WINDOW_S)


def window_levels(samples: array) -> list[float]:
    """The loudness of each whole window of float `samples`, in dBFS.
    `map` multiplies in C: this is several million samples for a long
    recording, and a Python expression per sample took seconds."""
    levels = []
    for at in range(0, len(samples) - _WINDOW + 1, _WINDOW):
        window = samples[at:at + _WINDOW]
        levels.append(decibels(math.sqrt(sum(map(operator.mul, window, window)) / _WINDOW)))
    return levels


def qt_decoder(path: Path, parent: QObject):
    """A `QAudioDecoder` of `path`, asked for mono floats at `_RATE`."""
    from PySide6.QtMultimedia import QAudioDecoder, QAudioFormat

    audio_format = QAudioFormat()
    audio_format.setSampleFormat(QAudioFormat.SampleFormat.Float)
    audio_format.setSampleRate(_RATE)
    audio_format.setChannelCount(1)
    decoder = QAudioDecoder(parent)
    decoder.setAudioFormat(audio_format)
    decoder.setSource(QUrl.fromLocalFile(str(path)))
    return decoder


class LoudnessProbe(QObject):
    """Decodes `path`'s sound and says how loud each window of it is.

    `make_decoder` is `qt_decoder` but in a test, which hands over buffers
    of its own making.
    """

    # A `Loudness`: with no levels in it where there is no sound to read.
    ready = Signal(object)
    failed = Signal(str)

    def __init__(self, path: Path, parent: QObject | None = None, *, make_decoder=qt_decoder):
        super().__init__(parent)
        self.path = path
        self._samples = array("f")
        self._levels: list[float] = []
        self._first_s: float | None = None
        self._done = False
        self._decoder = make_decoder(path, self)
        self._decoder.bufferReady.connect(self._drain)
        self._decoder.finished.connect(self._finish)
        self._decoder.error.connect(self._on_error)

    def start(self) -> None:
        self._decoder.start()

    def stop(self) -> None:
        self._done = True
        self._decoder.stop()

    def _drain(self) -> None:
        while not self._done and self._decoder.bufferAvailable():
            buffer = self._decoder.read()
            raw = buffer.constData()[:buffer.byteCount()].tobytes()
            if not raw or len(raw) % 4:
                continue
            if self._first_s is None:
                self._first_s = max(0.0, buffer.startTime() / 1_000_000)
            self._samples.frombytes(raw)
            self._measure()

    def _measure(self) -> None:
        """Every whole window there is so far; what is left over waits for
        the next buffer."""
        whole = len(self._samples) // _WINDOW * _WINDOW
        self._levels += window_levels(self._samples[:whole])
        del self._samples[:whole]

    def _on_error(self, *_error) -> None:
        if not self._done:
            self.stop()
            self.failed.emit(self._decoder.errorString() or tr("its sound could not be read"))

    def _finish(self) -> None:
        if self._done:
            return
        self._drain()
        self._done = True
        self._decoder.stop()
        self.ready.emit(Loudness(self._first_s or 0.0, WINDOW_S, self._levels))
