"""Stand-ins for the bus and for the Qt Multimedia objects recorders are built of."""

from unittest.mock import Mock

import jeepney
from PyQt6.QtCore import QSize, QThread
from PyQt6.QtMultimedia import QMediaRecorder, QVideoFrame, QVideoFrameFormat

from snipux.recording.windows import WindowsRecorderBackend


def error_reply(message):
    """A jeepney error reply.

    The blocking API *returns* these rather than raising, and the body is a
    bare `(message,)` -- the same arity a `Properties.Get` variant reply
    has, which is exactly why one used to get unpacked as the other.
    """
    reply = Mock(body=(message,))
    reply.header.message_type = jeepney.MessageType.error
    return reply


def fake_connection(reply=None, reply_error=None):
    """A `Mock` standing in for jeepney's blocking connection, mirroring
    `test_capture.py`'s style of monkeypatching `open_dbus_connection`
    rather than talking to a real session bus -- there is none in headless
    CI.
    """
    connection = Mock()
    if reply_error is not None:
        connection.send_and_get_reply = Mock(side_effect=reply_error)
    else:
        connection.send_and_get_reply = Mock(return_value=reply)
    return connection


# --- WindowsRecorderBackend -------------------------------------------------
#
# None of QScreenCapture/QVideoSink/QMediaRecorder/QVideoFrameInput can
# produce a real frame stream under QT_QPA_PLATFORM=offscreen -- there is no
# real screen for QScreenCapture to capture pixels *from*. So, mirroring
# GnomeScreencastBackend's tests monkeypatching open_dbus_connection instead
# of talking to a real session bus, these substitute small fakes (through
# WindowsRecorderBackend's constructor-injected factories) for the Qt
# Multimedia objects and drive them synchronously.
#
# What these tests can prove, per docs/design/recording.md's "what a green
# suite will and will not prove": which branch runs and what it constructs;
# the crop-rect and byte-copy arithmetic; that sendVideoFrame is only ever
# called in response to a ready signal, and that a frame arriving before the
# next one replaces rather than queues; error-signal-to-exception wiring;
# stop()'s teardown order; and that the crop actually executes on a
# different thread than the one that delivered the frame. What they cannot
# prove -- a real recording plays back, and 28fps at 1280x720 -- needs a
# real Windows session with a monitor and is out of pytest's reach entirely.


class FakeSignal:
    """A minimal stand-in for a pyqtSignal on the plain (non-QObject) fakes
    below: enough for production code's `.connect(slot, type)` /
    `.disconnect(slot)` / (test-side) `.emit(*args)` to work, without
    needing a real Qt signal or a real cross-thread event loop for the
    fakes that don't need one -- see `_QueuedSignal` further down for the
    two spots (`QVideoSink`/`QVideoFrameInput`) that do.
    """

    def __init__(self):
        self.connections = []

    def connect(self, slot, type=None):
        self.connections.append((slot, type))

    def disconnect(self, slot=None):
        if slot is None:
            self.connections = []
            return
        before = len(self.connections)
        self.connections = [(s, t) for s, t in self.connections if s != slot]
        if len(self.connections) == before:
            raise TypeError("disconnect() failed: not connected")

    def emit(self, *args):
        for slot, _type in list(self.connections):
            slot(*args)


class FakeScreenCapture:
    def __init__(self, fail_message=None):
        self.errorOccurred = FakeSignal()
        self._fail_message = fail_message
        self.active_calls = []
        # Recorded in order against `active_calls` so a test can assert the
        # screen was chosen *before* the capture went live -- an active
        # capture is already delivering the default screen's frames.
        self.screen_calls = []

    def setScreen(self, screen):
        self.screen_calls.append(screen)

    def setActive(self, active):
        self.active_calls.append(active)
        if active and self._fail_message:
            self.errorOccurred.emit(None, self._fail_message)


class FakeRecorder:
    """Mirrors the real `QMediaRecorder` contract `WindowsRecorderBackend`
    actually uses: `errorChanged` (not `errorOccurred`) plus `error()`/
    `errorString()` -- see `windows.pipeline.wire_errors()`'s
    docstring for why `errorOccurred` itself is unusable in this
    PyQt6/QtMultimedia build.
    """

    def __init__(self, fail_message=None, can_pause=True):
        self.errorChanged = FakeSignal()
        self._fail_message = fail_message
        self._error = QMediaRecorder.Error.NoError
        self._error_string = ""
        self.media_format = None
        self.output_location = None
        self.record_calls = 0
        self.stop_calls = 0
        self.pause_calls = 0
        self.video_frame_rate = None
        self.set_video_frame_rate_calls = []
        self._state = QMediaRecorder.RecorderState.StoppedState
        # Real hardware Qt's own pause() is allowed to silently refuse --
        # see WindowsRecorderBackend.pause()'s docstring. False here is
        # what a test drives that refusal with: recorderState() simply
        # never moves to PausedState.
        self._can_pause = can_pause

    def setMediaFormat(self, media_format):
        self.media_format = media_format

    def setOutputLocation(self, url):
        self.output_location = url

    def setVideoFrameRate(self, frame_rate):
        self.video_frame_rate = frame_rate
        self.set_video_frame_rate_calls.append(frame_rate)

    def record(self):
        self.record_calls += 1
        self._state = QMediaRecorder.RecorderState.RecordingState
        if self._fail_message:
            self._error = QMediaRecorder.Error.ResourceError
            self._error_string = self._fail_message
            self.errorChanged.emit()

    def stop(self):
        self.stop_calls += 1
        # Fakes settle synchronously -- real QMediaRecorder.stop() isn't
        # documented as synchronous, which is exactly why
        # stopping.reached_stopped() checks recorderState()
        # rather than assuming.
        self._state = QMediaRecorder.RecorderState.StoppedState

    def pause(self):
        self.pause_calls += 1
        if self._can_pause:
            self._state = QMediaRecorder.RecorderState.PausedState
        # else: exactly what Qt itself documents as allowed -- the call
        # returns and recorderState() simply never moves.

    def recorderState(self):
        return self._state

    def error(self):
        return self._error

    def errorString(self):
        return self._error_string


class FakeCaptureSession:
    def __init__(self):
        self.screen_capture = None
        self.recorder = None
        self.video_sink = None
        self.video_frame_input = None
        self.audio_input = None
        self.audio_buffer_input = None

    def setAudioInput(self, audio_input):
        self.audio_input = audio_input

    def setAudioBufferInput(self, audio_buffer_input):
        self.audio_buffer_input = audio_buffer_input

    def setScreenCapture(self, screen_capture):
        self.screen_capture = screen_capture

    def setRecorder(self, recorder):
        self.recorder = recorder

    def setVideoSink(self, video_sink):
        self.video_sink = video_sink

    def setVideoFrameInput(self, video_frame_input):
        self.video_frame_input = video_frame_input


class FakeVideoSink:
    def __init__(self):
        self.videoFrameChanged = FakeSignal()


class FakeVideoFrameInput:
    def __init__(self):
        self.readyToSendVideoFrame = FakeSignal()
        self.sent_frames = []

    def sendVideoFrame(self, frame):
        self.sent_frames.append(frame)
        return True


class FakeThread(QThread):
    """A real `QThread` subclass, not a plain fake -- `RegionCropWorker
    .moveToThread()` is a real `QObject` method and PyQt rejects anything
    that isn't an actual `QThread` there. Overriding `start()`/`quit()`/
    `wait()` records calls without ever spinning a real OS thread or event
    loop; `TestRegionCropRunsOffTheDeliveryThread` is the one test that
    needs a real running thread and uses a bare `QThread` instead of this.
    """

    def __init__(self):
        super().__init__()
        self.start_calls = 0
        self.quit_calls = 0
        self.wait_calls = 0

    def start(self):
        self.start_calls += 1

    def quit(self):
        self.quit_calls += 1

    def wait(self):
        self.wait_calls += 1


def make_frame(width, height, pixel_value_at):
    """A real `QVideoFrame`, `Format_BGRA8888`, with every pixel's four
    bytes set to `pixel_value_at(row, col)` -- real because `crop_frame`
    maps/reads/writes actual `QVideoFrame` buffers, which is exactly the
    row-wise-vs-toImage() distinction this ticket cares about, and PyQt6's
    QtMultimedia value types (unlike QScreenCapture itself) work fine
    under `QT_QPA_PLATFORM=offscreen`.
    """
    frame = QVideoFrame(
        QVideoFrameFormat(
            QSize(width, height), QVideoFrameFormat.PixelFormat.Format_BGRA8888
        )
    )
    assert frame.map(QVideoFrame.MapMode.WriteOnly)
    try:
        stride = frame.bytesPerLine(0)
        bits = frame.bits(0)
        bits.setsize(stride * height)
        for row in range(height):
            row_bytes = bytearray(stride)
            for col in range(width):
                value = pixel_value_at(row, col) & 0xFF
                row_bytes[col * 4 : col * 4 + 4] = bytes([value, value, value, value])
            bits[row * stride : row * stride + stride] = bytes(row_bytes)
    finally:
        frame.unmap()
    return frame


def read_pixel(frame, row, col):
    assert frame.map(QVideoFrame.MapMode.ReadOnly)
    try:
        stride = frame.bytesPerLine(0)
        bits = frame.bits(0)
        bits.setsize(stride * frame.height())
        offset = row * stride + col * 4
        return bits[offset][0]
    finally:
        frame.unmap()


def windows_backend(**overrides):
    factories = dict(
        screen_capture_factory=FakeScreenCapture,
        capture_session_factory=FakeCaptureSession,
        recorder_factory=FakeRecorder,
        video_sink_factory=FakeVideoSink,
        video_frame_input_factory=FakeVideoFrameInput,
        thread_factory=FakeThread,
        # No fake writes a file, so there is nothing for the real check
        # to read; the tests about finalising pass their own.
        finalised_check=lambda path: True,
    )
    factories.update(overrides)
    return WindowsRecorderBackend(**factories)


class FakeAudioDevice:
    def __init__(self, null=False):
        self._null = null

    def isNull(self):
        return self._null


class FakeAudioInput:
    """Stands in for `QAudioInput` -- a test must never open the real
    microphone."""

    def __init__(self, null_device=False):
        self._device = FakeAudioDevice(null_device)

    def device(self):
        return self._device
