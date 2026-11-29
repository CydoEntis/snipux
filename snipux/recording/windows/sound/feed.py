"""Handing sound to Qt's recorder, as fast as it will take it."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable

from PyQt6.QtCore import QCoreApplication, QEventLoop, QObject, Qt, pyqtSignal
from PyQt6.QtMultimedia import QAudioBuffer, QAudioFormat

from .convert import FRAME_BYTES, RATE
from .track import Chunk

# The longest silence sent at once.
_SILENCE_FRAMES = RATE // 4
# How many pieces a recorder that has stopped taking any may leave waiting
# before the rest is kept as silence, which costs nothing to hold. Windows
# hands sound over a hundredth of a second at a time, so about a minute.
_MOST_WAITING = 6000
_POLL_SECONDS = 0.005


def audio_format() -> QAudioFormat:
    made = QAudioFormat()
    made.setSampleRate(RATE)
    made.setChannelCount(2)
    made.setSampleFormat(QAudioFormat.SampleFormat.Float)
    return made


class SoundFeed(QObject):
    """What has been heard and not yet taken.

    `write` is called from the listening thread; everything Qt is done on
    this object's own. Late is harmless -- the recorder counts samples, not
    time -- so a window that is busy for a second costs the sound nothing.
    """

    _arrived = pyqtSignal()

    def __init__(self, buffer_input):
        super().__init__()
        self._input = buffer_input
        self._format = audio_format()
        self._waiting: deque[Chunk] = deque()
        self._wake: Callable[[], None] | None = self._arrived.emit
        # Queued, so neither can land inside the send that caused it.
        queued = Qt.ConnectionType.QueuedConnection
        self._arrived.connect(self.send, queued)
        self._input.readyToSendAudioBuffer.connect(self.send, queued)

    def write(self, chunks: list[Chunk]) -> None:
        for chunk in chunks:
            if isinstance(chunk, bytes) and len(self._waiting) >= _MOST_WAITING:
                chunk = len(chunk) // FRAME_BYTES
            self._waiting.append(chunk)
        wake = self._wake
        if chunks and wake is not None:
            wake()

    def send(self) -> None:
        while self._waiting:
            chunk = self._waiting[0]
            frames = min(chunk, _SILENCE_FRAMES) if isinstance(chunk, int) else 0
            pcm = chunk if isinstance(chunk, bytes) else bytes(frames * FRAME_BYTES)
            if not self._input.sendAudioBuffer(QAudioBuffer(pcm, self._format)):
                return
            if isinstance(chunk, int) and chunk > frames:
                self._waiting[0] = chunk - frames
            else:
                self._waiting.popleft()

    def drain(self, seconds: float) -> bool:
        """Send everything, for at most `seconds`. Whether it all went.

        The event loop has to run meanwhile: a recorder that refused a
        buffer goes on refusing until it has (measured on Qt 6.12).
        """
        deadline = time.monotonic() + seconds
        self.send()
        while self._waiting and time.monotonic() < deadline:
            QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
            time.sleep(_POLL_SECONDS)
            self.send()
        return not self._waiting

    def close(self) -> None:
        """Nothing written from here on wakes the recorder."""
        self._wake = None
        self._waiting.clear()
