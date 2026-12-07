"""The sound of an MP4 export."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QByteArray, QObject, QUrl, pyqtSignal
from PyQt6.QtMultimedia import QAudioBuffer, QAudioDecoder, QAudioFormat

from ... import speed
from .faster import kept_sound


class SoundFeed(QObject):
    """The sound of `start`..`end` (seconds) of `source`, without its `gaps`
    and with its `stretches` played faster, handed to a recorder as that and
    nothing else.

    Every time here is counted in frames of sound from the in-point, and
    what is sent is contiguous by construction: a gap in the source becomes
    silence and an overlap is dropped, because the encoder counts frames and
    does not read the timestamps that would say otherwise.
    """

    # Whether there is any sound, which the recorder has to be told before
    # it starts. Once.
    settled = pyqtSignal(bool)
    finished = pyqtSignal()

    # What AAC is fed everywhere, so nothing downstream resamples.
    _RATE = 48000
    _CHANNELS = 2
    _FRAME_BYTES = 2 * _CHANNELS

    def __init__(
        self, source: Path, start: float, end: float, parent=None, *, gaps=(),
        stretches=(),
    ):
        super().__init__(parent)
        self.done = False
        self._start = round(start * self._RATE)
        self._length = max(0, round(end * self._RATE) - self._start)
        self._pieces = self._in_frames(gaps, stretches)
        # How far into the range, gaps and all, and how much of it is out.
        self._taken = 0
        self._sent = 0
        self._input = None
        self._settled = False
        self._decoded_all = False
        self._chunk = b""
        self._format = QAudioFormat()
        self._format.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        self._format.setSampleRate(self._RATE)
        self._format.setChannelCount(self._CHANNELS)
        self._decoder = QAudioDecoder(self)
        self._decoder.setAudioFormat(self._format)
        self._decoder.bufferReady.connect(self._advance)
        self._decoder.finished.connect(self._on_decoded_all)
        self._decoder.error.connect(self._on_decoded_all)
        self._decoder.setSource(QUrl.fromLocalFile(str(source)))

    def _in_frames(self, gaps, stretches) -> list[speed.Piece]:
        """What is kept, in frames of sound from the in-point."""
        def frame(seconds: float) -> int:
            return round(seconds * self._RATE) - self._start

        edges = [0, *(frame(edge) for gap in gaps for edge in gap), self._length]
        faster = [
            speed.Stretch(frame(each.start), frame(each.end), each.times)
            for each in stretches
        ]
        return speed.paced(list(zip(edges[::2], edges[1::2])), faster)

    def start(self) -> None:
        self._decoder.start()

    def feed(self, audio_input) -> None:
        """Send everything to `audio_input` from here on."""
        self._input = audio_input
        audio_input.readyToSendAudioBuffer.connect(self._advance)
        self._advance()

    def stop(self) -> None:
        self.done = True
        self._decoder.stop()

    def _on_decoded_all(self, *_error) -> None:
        self._decoded_all = True
        self._advance()

    def _settle(self, has_sound: bool) -> None:
        if not self._settled:
            self._settled = True
            self.settled.emit(has_sound)

    def _advance(self) -> None:
        # Nothing is read before there is somewhere to send it: the decoder
        # waits to be read, and a long recording's sound is not held here.
        if self.done:
            return
        if self._input is None:
            if self._decoder.bufferAvailable():
                self._settle(True)
            elif self._decoded_all:
                self.done = True
                self._settle(False)
            return
        while not self.done:
            if self._chunk and not self._send():
                return          # back-pressure; readyToSendAudioBuffer retries
            if self._taken >= self._length:
                self._finish()
            elif self._decoder.bufferAvailable():
                buffer = self._decoder.read()
                if buffer.isValid():
                    self._take(
                        buffer.constData().asstring(buffer.byteCount()),
                        buffer.startTime(),
                    )
            elif self._decoded_all:
                self._finish()
            else:
                return

    def _take(self, data: bytes, starts_us: int) -> None:
        """Cut one decoded buffer down to what comes next in the range."""
        first = round(starts_us * self._RATE / 1_000_000) - self._start
        skip = max(0, self._taken - first)
        gap = max(0, first - self._taken)
        room = self._length - self._taken
        sound = data[skip * self._FRAME_BYTES:]
        if not sound:
            return
        # A gap of a frame or two is the timestamp's own rounding. Filled,
        # it would be a click at every buffer.
        silence = b"\0" * (gap * self._FRAME_BYTES) if gap > self._RATE // 100 else b""
        chunk = (silence + sound)[: room * self._FRAME_BYTES]
        at, self._taken = self._taken, self._taken + len(chunk) // self._FRAME_BYTES
        self._chunk = kept_sound(chunk, at, self._pieces, self._CHANNELS)

    def _send(self) -> bool:
        buffer = QAudioBuffer(
            QByteArray(self._chunk), self._format, round(self._sent * 1_000_000 / self._RATE)
        )
        if not self._input.sendAudioBuffer(buffer):
            return False
        self._sent += len(self._chunk) // self._FRAME_BYTES
        self._chunk = b""
        return True

    def _finish(self) -> None:
        self.done = True
        self._decoder.stop()
        self.finished.emit()
