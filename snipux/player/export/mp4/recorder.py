"""The recorder an MP4 export's frames go to."""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QObject, QSize, QTimer, QUrl, Signal
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import (
    QMediaCaptureSession,
    QMediaFormat,
    QMediaRecorder,
    QVideoFrame,
    QVideoFrameFormat,
)

from ....design import tokens
from ....recording import mp4_is_finalised
from ....i18n import tr

# How long the recorder is given to close an exported file.
FINISH_TIMEOUT_S = 30.0
# What Settings says, where that is not the recorder's own middle.
_QUALITIES = {
    "best": QMediaRecorder.Quality.VeryHighQuality, "small": QMediaRecorder.Quality.LowQuality,
}


class Mp4Recorder(QObject):
    """Pictures -> `QVideoFrameInput` -> `QMediaRecorder` -> `part`."""

    # The first frame has come, so it is recording.
    started = Signal()
    # Everything handed over so far has gone in.
    drained = Signal()
    # The file is whole. `written` says where it is.
    closed = Signal()
    failed = Signal(str)

    def __init__(self, part: Path, parent: QObject | None = None, *, quality: str = "balanced"):
        super().__init__(parent)
        self._part = part
        self._quality = quality
        # Where the recorder actually wrote.
        self.written = part
        self.recorder: QMediaRecorder | None = None
        self.video_input = None
        self.audio_input = None
        self._queue: list[QVideoFrame] = []
        self._fps = float(tokens.PLAYER_FPS)
        self._format: QVideoFrameFormat | None = None
        self._stopped = False
        self.is_closing = False          # every frame sent; the file is closing
        self._give_up_at = 0.0

    def open(self) -> None:
        # Here rather than above: nothing but this needs a Qt that has it.
        from PySide6.QtMultimedia import QVideoFrameInput

        self._session = QMediaCaptureSession(self)
        self.video_input = QVideoFrameInput(self)
        self._session.setVideoFrameInput(self.video_input)

        self.recorder = QMediaRecorder(self)
        self.recorder.setVideoFrameRate(self._fps)
        media_format = QMediaFormat(QMediaFormat.FileFormat.MPEG4)
        media_format.setVideoCodec(QMediaFormat.VideoCodec.H264)
        self.recorder.setMediaFormat(media_format)
        if self._quality in _QUALITIES:
            self.recorder.setQuality(_QUALITIES[self._quality])
        self.recorder.setOutputLocation(QUrl.fromLocalFile(str(self._part)))
        self._session.setRecorder(self.recorder)
        # `errorOccurred` and `recorderStateChanged` could not be connected
        # at all under the Qt bindings this was written against -- they had
        # no converter registered for QMediaRecorder's own Error and
        # RecorderState enums, and the connect() was refused. `errorChanged`
        # carries no arguments and `errorString()` is an ordinary QString,
        # so the same fact is reachable without the enum.
        self.recorder.errorChanged.connect(self._on_error)
        self.recorder.actualLocationChanged.connect(self._on_location)
        self.video_input.readyToSendVideoFrame.connect(self.drain)

    def set_rate(self, fps: float) -> None:
        """Encode at the rate the source was recorded at, when it says.

        A 60fps screen recording re-encoded at a declared 30 plays back at
        half speed in players that trust the container's rate over the
        frame timestamps.
        """
        self._fps = fps
        self.recorder.setVideoFrameRate(fps)

    def expect_sound(self) -> None:
        from PySide6.QtMultimedia import QAudioBufferInput

        media_format = self.recorder.mediaFormat()
        media_format.setAudioCodec(QMediaFormat.AudioCodec.AAC)
        self.recorder.setMediaFormat(media_format)
        self.audio_input = QAudioBufferInput(self)
        self._session.setAudioBufferInput(self.audio_input)

    def _on_error(self) -> None:
        reason = self.recorder.errorString()
        if reason:
            self.failed.emit(reason)

    def _on_location(self, url) -> None:
        """Taken from the recorder rather than assumed: it is free to correct
        the extension to match the container it chose, and reporting the
        path we asked for would name a file that may not exist.
        """
        local = url.toLocalFile()
        if local:
            self.written = Path(local)

    # -- frames --------------------------------------------------------------

    @property
    def has_started(self) -> bool:
        return self._format is not None

    @property
    def waiting(self) -> int:
        return len(self._queue)

    def add(self, image: QImage, offset_us: int) -> bool:
        frame = QVideoFrame(self._frame_format(image.size()))
        if not _copy_into(frame, image):
            return False
        frame.setStartTime(offset_us)
        frame.setEndTime(offset_us + int(1_000_000 / self._fps))
        self._queue.append(frame)
        return True

    def _frame_format(self, size: QSize) -> QVideoFrameFormat:
        """One `QVideoFrameFormat` for the whole export, made once.

        Every frame must carry a stream frame rate. `QVideoFrame(QImage)`
        is the obvious way to build a frame and leaves that rate at zero,
        which the encoder rejects -- it logs "Invalid frameRate 0" and then
        fails the recording after a single frame.

        This is also where `record()` finally happens: a QMediaRecorder
        refuses every setting once it is rolling ("Operation not permitted"),
        and the resolution is not known until a frame has arrived, so
        starting any earlier means recording at the wrong size or not at all.
        """
        if self._format is None:
            self._format = QVideoFrameFormat(
                size, QVideoFrameFormat.PixelFormat.Format_BGRX8888
            )
            self._format.setStreamFrameRate(float(self._fps))
            self.recorder.setVideoResolution(size)
            self.recorder.record()
            self.started.emit()
        return self._format

    def drain(self) -> None:
        while self._queue and not self._stopped:
            # Off the queue first: sending one can fail the export, and that
            # empties the queue before this has the answer.
            frame = self._queue.pop(0)
            if not self.video_input.sendVideoFrame(frame):
                if not self._stopped:
                    # back-pressure; readyToSendVideoFrame retries
                    self._queue.insert(0, frame)
                return
        self.drained.emit()

    # -- finishing -------------------------------------------------------------

    def close(self) -> None:
        self.is_closing = True
        self.recorder.stop()
        # The recorder finalises the container asynchronously, and for as
        # long as a slow disk takes. Polled because
        # `recorderStateChanged` could not be connected (see `open`).
        self._give_up_at = time.monotonic() + FINISH_TIMEOUT_S
        self._finish_timer = QTimer(self)
        self._finish_timer.setInterval(50)
        self._finish_timer.timeout.connect(self.check_finished)
        self._finish_timer.start()

    def check_finished(self) -> None:
        if self._stopped:
            self._finish_timer.stop()
            return
        stopped = self.recorder.recorderState() == QMediaRecorder.RecorderState.StoppedState
        # A file with no index is one nothing plays, whatever the recorder
        # says of itself.
        if stopped and mp4_is_finalised(str(self.written)):
            self._finish_timer.stop()
            self.closed.emit()
        elif time.monotonic() > self._give_up_at:
            self._finish_timer.stop()
            self.failed.emit(tr("the exported file was never finished"))

    def stop(self) -> None:
        self._stopped = True
        self._queue.clear()
        if self.recorder is not None:
            self.recorder.stop()


def _copy_into(frame: QVideoFrame, image: QImage) -> bool:
    """`image`'s pixels into `frame`, which has the same size."""
    if not frame.map(QVideoFrame.MapMode.WriteOnly):
        return False
    stride = frame.bytesPerLine(0)
    row_bytes = image.width() * 4
    bits = frame.bits(0)
    bits = bits[:frame.mappedBytes(0)]
    if stride == row_bytes == image.bytesPerLine():
        size = row_bytes * image.height()
        bits[0:size] = image.constBits()[:size].tobytes()
    else:
        for y in range(image.height()):
            start = y * stride
            bits[start:start + row_bytes] = image.constScanLine(y)[:row_bytes].tobytes()
    frame.unmap()
    return True
