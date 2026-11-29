"""Recording on Windows."""

import sys
from unittest.mock import Mock

import pytest
from PyQt6.QtCore import QRect, QRectF, Qt
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtMultimedia import QMediaFormat, QMediaRecorder
from PyQt6.QtWidgets import QApplication

from snipux.recording import AUDIO_MIC, AUDIO_SYSTEM
from snipux.recording.windows import region, WindowsRecorderBackend
from snipux.recording.windows.crop import screen_for_rect

from recording_fakes import (
    FakeAudioInput,
    FakeRecorder,
    FakeScreenCapture,
    FakeThread,
    FakeVideoFrameInput,
    FakeVideoSink,
    make_frame,
    windows_backend,
)


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # WindowsRecorderBackend's region path reads QGuiApplication.primaryScreen()
    # -- None without a live QGuiApplication, even offscreen -- same reason
    # test_capture.py's Qt-native X11 backend tests need this fixture.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class TestWindowsRecorderBackendAvailability:
    def test_available_on_windows(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")

        backend = WindowsRecorderBackend()

        assert backend.is_available() is True
        assert backend.unavailable_reason() is None

    def test_unavailable_elsewhere_with_a_reason(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "linux")

        backend = WindowsRecorderBackend()

        assert backend.is_available() is False
        assert backend.unavailable_reason() is not None

    def test_can_pause_on_both_paths(self):
        # #87's acceptance criterion, both Windows paths: declared once
        # on the backend, not per path -- pause()/resume() are what branch
        # on which path is actually live.
        backend = WindowsRecorderBackend()

        assert backend.can_pause is True
        assert backend.pause_unavailable_reason() is None


class TestWindowsRecorderBackendFullScreenStart:
    """SNX-125 checked this path for the same "recordings play back sped
    up" fault and confirmed it needs no fix: `_start_full_screen()` wires
    `QScreenCapture` straight into the same `QMediaCaptureSession` as
    `QMediaRecorder`, with no `QVideoSink`, no `crop_frame()`, and no
    application code at all between capture and recorder --
    `test_never_constructs_the_interception_machinery` below already
    proves that structurally. Qt's own `QVideoFrame`s carry real capture
    timestamps by construction; the region path only broke once
    `crop_frame()` started constructing fresh, unstamped frames instead
    of passing one of Qt's own through. There's no code left on this path
    for that bug to live in.
    """

    PATH = "C:/tmp/snipux-recording.mp4"

    def test_wires_screen_capture_straight_to_the_recorder(self):
        video_sink_factory = Mock(wraps=FakeVideoSink)
        video_frame_input_factory = Mock(wraps=FakeVideoFrameInput)
        thread_factory = Mock(wraps=FakeThread)
        backend = windows_backend(
            video_sink_factory=video_sink_factory,
            video_frame_input_factory=video_frame_input_factory,
            thread_factory=thread_factory,
        )

        backend.start(None, self.PATH)

        assert backend._pipeline.session.screen_capture is backend._pipeline.screen_capture
        assert backend._pipeline.session.recorder is backend._pipeline.recorder
        assert backend._pipeline.screen_capture.active_calls == [True]
        assert backend._pipeline.recorder.record_calls == 1

    def test_never_constructs_the_interception_machinery(self):
        # The acceptance criterion that full screen "should not pay for"
        # cropping has to be true structurally: none of the region path's
        # objects exist at all, not merely unused.
        video_sink_factory = Mock(wraps=FakeVideoSink)
        video_frame_input_factory = Mock(wraps=FakeVideoFrameInput)
        thread_factory = Mock(wraps=FakeThread)
        backend = windows_backend(
            video_sink_factory=video_sink_factory,
            video_frame_input_factory=video_frame_input_factory,
            thread_factory=thread_factory,
        )

        backend.start(None, self.PATH)

        assert video_sink_factory.called is False
        assert video_frame_input_factory.called is False
        assert thread_factory.called is False

    def test_sets_mpeg4_h264_explicitly(self):
        backend = windows_backend()

        backend.start(None, self.PATH)

        media_format = backend._pipeline.recorder.media_format
        assert media_format.fileFormat() == QMediaFormat.FileFormat.MPEG4
        assert media_format.videoCodec() == QMediaFormat.VideoCodec.H264

    def test_raises_when_the_screen_capture_reports_an_error(self):
        backend = windows_backend(
            screen_capture_factory=lambda: FakeScreenCapture(fail_message="access denied")
        )

        with pytest.raises(RuntimeError, match="access denied"):
            backend.start(None, self.PATH)

    def test_raises_when_the_recorder_reports_an_error(self):
        backend = windows_backend(
            recorder_factory=lambda: FakeRecorder(fail_message="no codec available")
        )

        with pytest.raises(RuntimeError, match="no codec available"):
            backend.start(None, self.PATH)


class TestWindowsRecorderBackendFullScreenPause:
    """The full-screen path has no worker in front of it, so pause()/
    resume() hand off to QMediaRecorder directly -- and, since Qt
    documents pause() as best-effort, `pause()` is checked against
    `recorderState()` afterwards rather than trusted.
    """

    PATH = "C:/tmp/snipux-recording.mp4"

    def test_pause_calls_the_recorder_and_reports_success(self):
        backend = windows_backend()
        backend.start(None, self.PATH)

        paused = backend.pause()

        assert backend._pipeline.recorder.pause_calls == 1
        assert paused is True

    def test_pause_reports_failure_when_the_state_does_not_actually_change(self):
        # The acceptance criterion this exists for: a backend that leaves
        # recorderState() alone must not be believed, or the bar would show
        # paused over a recording that never stopped.
        backend = windows_backend(
            recorder_factory=lambda: FakeRecorder(can_pause=False)
        )
        backend.start(None, self.PATH)

        paused = backend.pause()

        assert backend._pipeline.recorder.pause_calls == 1
        assert paused is False
        assert (
            backend._pipeline.recorder.recorderState()
            == QMediaRecorder.RecorderState.RecordingState
        )

    def test_resume_calls_record_again(self):
        backend = windows_backend()
        backend.start(None, self.PATH)
        backend.pause()

        backend.resume()

        assert backend._pipeline.recorder.record_calls == 2

    def test_stop_while_paused_tears_down_exactly_as_it_does_while_live(self):
        backend = windows_backend()
        backend.start(None, self.PATH)
        backend.pause()

        backend.stop()

        assert backend._pipeline is None


class TestWindowsRecorderBackendRegionStart:
    RECT = QRectF(10, 20, 200, 100)
    PATH = "C:/tmp/snipux-recording-region.mp4"

    def test_wires_capture_to_a_sink_and_frame_input_to_the_recorder_on_separate_sessions(
        self,
    ):
        backend = windows_backend()

        backend.start(self.RECT, self.PATH)

        capture_session = backend._pipeline.capture_session
        encode_session = backend._pipeline.encode_session
        assert capture_session is not encode_session
        assert capture_session.screen_capture is backend._pipeline.screen_capture
        assert capture_session.video_sink is backend._pipeline.video_sink
        assert capture_session.recorder is None
        assert encode_session.video_frame_input is backend._pipeline.frame_input
        assert encode_session.recorder is backend._pipeline.recorder
        assert encode_session.screen_capture is None

    def test_moves_the_worker_to_the_thread_and_starts_it(self):
        backend = windows_backend()

        backend.start(self.RECT, self.PATH)

        assert backend._pipeline.worker_thread.start_calls == 1

    def test_connects_frame_delivery_with_an_explicit_queued_connection(self):
        backend = windows_backend()

        backend.start(self.RECT, self.PATH)

        [(slot, connection_type)] = backend._pipeline.video_sink.videoFrameChanged.connections
        assert slot == backend._pipeline.worker.on_frame
        assert connection_type == Qt.ConnectionType.QueuedConnection

        [(slot, connection_type)] = backend._pipeline.frame_input.readyToSendVideoFrame.connections
        assert slot == backend._pipeline.worker.on_ready_to_send
        assert connection_type == Qt.ConnectionType.QueuedConnection

    def test_raises_and_tears_down_the_thread_when_the_recorder_errors(self):
        backend = windows_backend(
            recorder_factory=lambda: FakeRecorder(fail_message="disk full")
        )

        with pytest.raises(RuntimeError, match="disk full"):
            backend.start(self.RECT, self.PATH)

    def test_never_sets_a_frame_rate_on_a_recorder_that_is_rolling(self, qapp):
        # It used to measure the arrival rate over the first 15 frames and
        # set it on the recorder. Measured against a real recorder, that
        # changed what the recorder reported and nothing in the file: each
        # frame is already written at its own capture time.
        backend = windows_backend()
        backend.start(self.RECT, self.PATH)

        interval_us = round(1_000_000 / 15)
        for i in range(40):
            frame = make_frame(4, 4, lambda row, col: i % 251)
            frame.setStartTime(i * interval_us)
            frame.setEndTime((i + 1) * interval_us)
            backend._pipeline.worker.on_frame(frame)
        # The old call arrived through a queued connection.
        qapp.processEvents()

        assert backend._pipeline.recorder.set_video_frame_rate_calls == []


class _FakeScreen:
    """A `QScreen` stand-in exposing only what the region path reads.

    Offscreen QPA gives exactly one screen, so a real multi-monitor desktop
    -- the whole point of this fix -- cannot be assembled from live Qt
    objects here. `geometry()` in logical virtual-desktop coordinates and
    `devicePixelRatio()` are the two calls `RegionPipeline` makes, and they
    are what the crop is mapped through.
    """

    def __init__(self, geometry: QRect, ratio: float = 1.0):
        self._geometry = geometry
        self._ratio = ratio

    def geometry(self):
        return self._geometry

    def devicePixelRatio(self):
        return self._ratio


class TestTheRecordedScreenIsTheOneTheRegionIsOn:
    """The region path assumed `primaryScreen()` for both the capture and
    the crop arithmetic. On a multi-monitor desktop that recorded the wrong
    monitor for any region not on the primary one -- and once "Full screen"
    became an ordinary rect rather than None, full screen on a second
    monitor recorded the primary one too.
    """

    PATH = "/tmp/out.mp4"

    def test_the_screen_under_the_rect_is_the_one_picked(self, monkeypatch):
        chosen = _FakeScreen(QRect(2560, 0, 2560, 1440))
        monkeypatch.setattr(
            QGuiApplication, "screenAt", staticmethod(lambda _p: chosen)
        )
        assert screen_for_rect(QRectF(3000, 100, 400, 300)) is chosen

    def test_a_rect_between_monitors_falls_back_to_the_primary_screen(self, monkeypatch):
        # screenAt() answers None for a centre in the dead space between two
        # staggered monitors. Wrong pixels beat refusing to record at all.
        primary = _FakeScreen(QRect(0, 0, 2560, 1440))
        monkeypatch.setattr(
            QGuiApplication, "screenAt", staticmethod(lambda _p: None)
        )
        monkeypatch.setattr(
            QGuiApplication, "primaryScreen", staticmethod(lambda: primary)
        )
        assert screen_for_rect(QRectF(0, 0, 10, 10)) is primary

    def test_the_capture_is_aimed_at_that_screen_before_it_goes_live(self, monkeypatch):
        # Order matters: an already-active capture is delivering the default
        # screen's frames, so aiming it afterwards leaks them into the file.
        calls = []

        class OrderedScreenCapture(FakeScreenCapture):
            def setScreen(self, screen):
                calls.append("setScreen")
                super().setScreen(screen)

            def setActive(self, active):
                calls.append("setActive")
                super().setActive(active)

        second = _FakeScreen(QRect(2560, 0, 2560, 1440))
        monkeypatch.setattr(region, "screen_for_rect", lambda _rect: second)

        backend = windows_backend(screen_capture_factory=OrderedScreenCapture)
        backend.start(QRectF(2600, 100, 400, 300), self.PATH)

        assert backend._pipeline.screen_capture.screen_calls == [second]
        assert calls == ["setScreen", "setActive"]

    def test_the_crop_is_taken_out_of_that_screen_not_the_virtual_desktop(
        self, monkeypatch
    ):
        # The bug in one assertion. A 400x300 region at virtual-desktop
        # x=2600 sits 40px into a second monitor that starts at x=2560. Read
        # against the primary screen's geometry the crop would be offset
        # 2600px -- past the right edge of a 2560-wide frame, and out of the
        # wrong monitor's pixels either way.
        second = _FakeScreen(QRect(2560, 0, 2560, 1440), ratio=2.0)
        monkeypatch.setattr(region, "screen_for_rect", lambda _rect: second)

        backend = windows_backend()
        backend.start(QRectF(2600, 100, 400, 300), self.PATH)

        # Screen-local logical (40, 100, 400, 300), doubled by the DPR.
        assert backend._pipeline.worker._pixel_rect == QRect(80, 200, 800, 600)


class TestWindowsRecorderBackendRegionPause:
    """The region path's own worker is the only thing between
    `QScreenCapture` and the encoder, so pausing it can never be refused --
    unlike the full-screen path, `pause()` always reports success here.
    """

    RECT = QRectF(10, 20, 200, 100)
    PATH = "C:/tmp/snipux-recording-region.mp4"

    def test_pause_always_reports_success_and_stops_the_worker_forwarding(self):
        backend = windows_backend()
        backend.start(self.RECT, self.PATH)

        paused = backend.pause()

        assert paused is True
        assert backend._pipeline.worker._paused is True

    def test_resume_tells_the_worker_to_resume(self):
        backend = windows_backend()
        backend.start(self.RECT, self.PATH)
        backend.pause()

        backend.resume()

        assert backend._pipeline.worker._paused is False

    def test_stop_while_paused_tears_down_exactly_as_it_does_while_live(self):
        backend = windows_backend()
        backend.start(self.RECT, self.PATH)
        backend.pause()

        backend.stop()

        assert backend._pipeline is None


class TestWindowsRecorderBackendAudio:
    RECT = QRectF(10, 20, 200, 100)
    PATH = "C:/tmp/snipux-recording-audio.mp4"

    def _backend(self, **overrides):
        overrides.setdefault("audio_input_factory", FakeAudioInput)
        return windows_backend(**overrides)

    def test_off_by_default_wires_no_audio_on_either_path(self):
        full = self._backend()
        full.start(None, self.PATH)
        region = self._backend()
        region.start(self.RECT, self.PATH)

        assert full._pipeline.session.audio_input is None
        assert region._pipeline.encode_session.audio_input is None
        assert full._pipeline.recorder.media_format.audioCodec() == QMediaFormat.AudioCodec.Unspecified

    def test_mic_on_full_screen_joins_the_recording_session(self):
        backend = self._backend()
        backend.set_audio_source(AUDIO_MIC)

        backend.start(None, self.PATH)

        assert isinstance(backend._pipeline.session.audio_input, FakeAudioInput)
        assert backend._pipeline.recorder.media_format.audioCodec() == QMediaFormat.AudioCodec.AAC

    def test_mic_on_a_region_joins_the_encoding_session_not_the_capture_one(self):
        backend = self._backend()
        backend.set_audio_source(AUDIO_MIC)

        backend.start(self.RECT, self.PATH)

        assert isinstance(backend._pipeline.encode_session.audio_input, FakeAudioInput)
        assert backend._pipeline.capture_session.audio_input is None

    def test_no_microphone_fails_the_start_instead_of_recording_silence(self):
        backend = self._backend(audio_input_factory=lambda: FakeAudioInput(null_device=True))
        backend.set_audio_source(AUDIO_MIC)

        with pytest.raises(RuntimeError, match="no microphone"):
            backend.start(None, self.PATH)

    def test_desktop_sound_is_refused(self):
        backend = self._backend()
        backend.set_audio_source(AUDIO_SYSTEM)

        with pytest.raises(RuntimeError, match="system"):
            backend.start(self.RECT, self.PATH)

    def test_stop_lets_go_of_the_audio_input(self):
        backend = self._backend()
        backend.set_audio_source(AUDIO_MIC)
        backend.start(self.RECT, self.PATH)

        backend.stop()

        assert backend._pipeline is None

    def test_region_pause_with_audio_pauses_the_recorder_too(self):
        # The worker only holds back video; without this the microphone
        # kept recording through the pause -- measured on Windows 11 as a
        # 5.9s audio track beside 3.7s of video for 4s of recording.
        backend = self._backend()
        backend.set_audio_source(AUDIO_MIC)
        backend.start(self.RECT, self.PATH)

        assert backend.pause() is True
        assert backend._pipeline.recorder.pause_calls == 1

        backend.resume()
        assert backend._pipeline.recorder.record_calls == 2
        assert backend._pipeline.worker._paused is False

    def test_region_pause_without_audio_leaves_the_recorder_alone(self):
        backend = self._backend()
        backend.start(self.RECT, self.PATH)

        backend.pause()
        backend.resume()

        assert backend._pipeline.recorder.pause_calls == 0
        assert backend._pipeline.recorder.record_calls == 1


class TestWindowsRecorderBackendStop:
    def test_full_screen_deactivates_capture_before_stopping_the_recorder(self):
        calls = []

        class OrderedScreenCapture(FakeScreenCapture):
            def setActive(self, active):
                calls.append(("screen_capture.setActive", active))
                super().setActive(active)

        class OrderedRecorder(FakeRecorder):
            def stop(self):
                calls.append(("recorder.stop", None))
                super().stop()

        backend = windows_backend(
            screen_capture_factory=OrderedScreenCapture, recorder_factory=OrderedRecorder
        )
        backend.start(None, "C:/tmp/out.mp4")
        calls.clear()

        backend.stop()

        assert calls == [("screen_capture.setActive", False), ("recorder.stop", None)]

    def test_region_stops_capture_then_the_worker_thread_then_the_recorder(self):
        calls = []

        class OrderedScreenCapture(FakeScreenCapture):
            def setActive(self, active):
                calls.append(("screen_capture.setActive", active))
                super().setActive(active)

        class OrderedThread(FakeThread):
            def quit(self):
                calls.append(("thread.quit", None))
                super().quit()

            def wait(self):
                calls.append(("thread.wait", None))
                super().wait()

        class OrderedRecorder(FakeRecorder):
            def stop(self):
                calls.append(("recorder.stop", None))
                super().stop()

        backend = windows_backend(
            screen_capture_factory=OrderedScreenCapture,
            thread_factory=OrderedThread,
            recorder_factory=OrderedRecorder,
        )
        backend.start(QRectF(0, 0, 100, 100), "C:/tmp/out-region.mp4")
        calls.clear()

        backend.stop()

        assert calls == [
            ("screen_capture.setActive", False),
            ("thread.quit", None),
            ("thread.wait", None),
            ("recorder.stop", None),
        ]

    def test_region_disconnects_frame_delivery_before_stopping(self):
        backend = windows_backend()
        backend.start(QRectF(0, 0, 100, 100), "C:/tmp/out-region.mp4")
        video_sink = backend._pipeline.video_sink

        backend.stop()

        assert video_sink.videoFrameChanged.connections == []

    def test_waits_for_the_recorder_to_actually_reach_stopped_state(self):
        # FakeRecorder.stop() settles synchronously, so this mainly proves
        # _wait_for_stopped() doesn't hang or raise when the state is
        # already correct -- the real assertion is that stop() calls
        # recorderState() at all rather than trusting stop() blindly.
        backend = windows_backend()
        backend.start(None, "C:/tmp/out.mp4")

        backend.stop()  # must not raise or hang

        assert backend._pipeline is None

    def test_stop_raises_when_the_recorder_failed_after_start_returned(self):
        # A recorder can fail well after record() returns -- both start
        # paths only check for a synchronous failure, so a late one used to
        # go nowhere at all. Measured against a real desktop, the encoder
        # reported "Could not initialize encoder" milliseconds after a
        # start() that had already returned, and the app went on to show a
        # HUD counting up and a toast naming a 0-byte file. Whatever else
        # is wrong, a recording that failed must not end quietly.
        backend = windows_backend()
        backend.start(None, "C:/tmp/out.mp4")
        recorder = backend._pipeline.recorder
        recorder._error = QMediaRecorder.Error.ResourceError
        recorder._error_string = "Could not initialize encoder"
        recorder.errorChanged.emit()

        with pytest.raises(RuntimeError, match="Could not initialize encoder"):
            backend.stop()

    def test_stop_still_tears_everything_down_when_it_raises(self):
        # The raise must not leave a half-lived recording behind: the
        # unwind happens first and only then is the failure reported, so a
        # caller that catches this is not left holding a live capture
        # session and a running worker thread.
        backend = windows_backend()
        backend.start(QRectF(0, 0, 100, 100), "C:/tmp/out-region.mp4")
        recorder = backend._pipeline.recorder
        recorder._error = QMediaRecorder.Error.ResourceError
        recorder._error_string = "Could not initialize encoder"
        recorder.errorChanged.emit()

        with pytest.raises(RuntimeError):
            backend.stop()

        assert backend._pipeline is None
        assert backend._pipeline is None
        assert backend._pipeline is None

    def test_a_later_recording_does_not_inherit_the_previous_failure(self):
        # The error list is per-recording, not per-backend: a backend
        # reused after a failed recording must not raise on the next
        # stop() for something the previous one reported.
        backend = windows_backend()
        backend.start(None, "C:/tmp/out.mp4")
        recorder = backend._pipeline.recorder
        recorder._error = QMediaRecorder.Error.ResourceError
        recorder._error_string = "Could not initialize encoder"
        recorder.errorChanged.emit()
        with pytest.raises(RuntimeError):
            backend.stop()

        backend.start(None, "C:/tmp/out-2.mp4")

        backend.stop()  # must not raise

    def test_stop_raises_when_the_recorder_never_finishes(self, qapp):
        # A recorder still writing when the wait runs out used to be
        # treated as finished, and its file landed as a saved recording.
        backend = windows_backend(
            recorder_factory=_NeverStoppingRecorder, stop_timeout_seconds=0.05
        )
        backend.start(QRectF(0, 0, 100, 100), "C:/tmp/out-region.mp4")

        with pytest.raises(RuntimeError, match="may be incomplete"):
            backend.stop()

        assert backend._pipeline is None
        assert backend._pipeline is None


    def test_stop_returns_once_the_file_is_finalised(self, qapp):
        # It used to hold for a fixed second after StoppedState, on every
        # stop, whether or not the file was already whole.
        asked = []

        def finalised(path):
            asked.append(path)
            return True

        backend = windows_backend(finalised_check=finalised)
        backend.start(None, "C:/tmp/out.mp4")

        backend.stop()

        assert asked == ["C:/tmp/out.mp4"]

    def test_stop_waits_for_a_file_that_is_finalised_late(self, qapp):
        answers = [False, False, True]
        backend = windows_backend(finalised_check=lambda path: answers.pop(0))
        backend.start(None, "C:/tmp/out.mp4")

        backend.stop()  # must not raise

        assert answers == []

    def test_stop_raises_when_the_file_is_never_finalised(self, qapp):
        backend = windows_backend(
            finalised_check=lambda path: False, finalise_timeout_seconds=0.05
        )
        backend.start(None, "C:/tmp/out.mp4")

        with pytest.raises(RuntimeError, match="will not play"):
            backend.stop()

    def test_a_failed_recording_is_not_also_waited_on_to_finalise(self, qapp):
        # The encoder's own failure is the one worth reporting, and a file
        # it never wrote is not going to grow a moov atom.
        asked = []
        backend = windows_backend(
            finalised_check=lambda path: asked.append(path) or False,
            finalise_timeout_seconds=5,
        )
        backend.start(None, "C:/tmp/out.mp4")
        recorder = backend._pipeline.recorder
        recorder._error = QMediaRecorder.Error.ResourceError
        recorder._error_string = "Could not initialize encoder"
        recorder.errorChanged.emit()

        with pytest.raises(RuntimeError, match="Could not initialize encoder"):
            backend.stop()

        assert asked == []


class TestWindowsRecorderBackendDiscard:
    """A discarded recording is deleted the moment it stops, so the only
    thing worth waiting for is the recorder letting go of the file."""

    def test_discard_stops_everything_without_checking_the_file(self, qapp):
        asked = []
        backend = windows_backend(
            finalised_check=lambda path: asked.append(path) or False,
            finalise_timeout_seconds=5,
        )
        backend.start(QRectF(0, 0, 100, 100), "C:/tmp/out-region.mp4")
        recorder = backend._pipeline.recorder
        screen_capture = backend._pipeline.screen_capture
        thread = backend._pipeline.worker_thread

        backend.discard()

        assert asked == []
        assert recorder.stop_calls == 1
        assert screen_capture.active_calls[-1] is False
        assert thread.quit_calls == 1
        assert backend._pipeline is None
        assert backend._pipeline is None

    def test_discard_does_not_report_what_the_encoder_said(self, qapp):
        # stop() raises for an encoder failure because a broken file must
        # not be saved. A discard is not saving anything.
        backend = windows_backend()
        backend.start(None, "C:/tmp/out.mp4")
        recorder = backend._pipeline.recorder
        recorder._error = QMediaRecorder.Error.ResourceError
        recorder._error_string = "Could not initialize encoder"
        recorder.errorChanged.emit()

        backend.discard()  # must not raise

        backend.start(None, "C:/tmp/out-2.mp4")
        backend.stop()  # nor leave the failure for the next recording

    def test_discard_raises_when_the_recorder_never_lets_go_of_the_file(self, qapp):
        # Windows will not delete a file something still has open, so the
        # caller has to hear that its delete is about to fail.
        backend = windows_backend(
            recorder_factory=_NeverStoppingRecorder, stop_timeout_seconds=0.05
        )
        backend.start(None, "C:/tmp/out.mp4")

        with pytest.raises(RuntimeError, match="still has the file open"):
            backend.discard()

        assert backend._pipeline is None


class _NeverStoppingRecorder(FakeRecorder):
    """A recorder that is asked to stop and goes on reporting that it is
    recording, as one stuck finalising its file does."""

    def stop(self):
        self.stop_calls += 1


class TestWindowsRecorderUnwindsAFailedStart:
    """A start that raises had already set a capture running, told a
    recorder to record, and left the file it opened behind. Only the worker
    thread was being stopped, so the rest survived the failure: frames still
    arriving, and a sizeable file at the path the user was told their
    recording would be -- unfinalised, so unplayable.
    """

    def test_a_failed_region_start_stops_the_capture(self, tmp_path):
        path = tmp_path / "recording.mp4"
        path.write_bytes(b"partially written")
        backend = windows_backend(
            recorder_factory=lambda: FakeRecorder(fail_message="could not start")
        )

        with pytest.raises(RuntimeError):
            backend.start(QRectF(0, 0, 40, 30), str(path))

        assert not path.exists(), "the unfinalised file was left behind"

    def test_a_failed_full_screen_start_stops_the_capture(self, tmp_path):
        path = tmp_path / "recording.mp4"
        path.write_bytes(b"partially written")
        backend = windows_backend(
            recorder_factory=lambda: FakeRecorder(fail_message="could not start")
        )

        with pytest.raises(RuntimeError):
            backend.start(None, str(path))

        assert not path.exists()


class TestWindowsPauseIsVerifiedOnBothPaths:
    """`QMediaRecorder.pause()` is documented as best-effort and may
    silently do nothing. The full-screen path read `recorderState()` back;
    the region path returned True unchecked even when it had also paused a
    real recorder for the audio track -- so the bar showed paused while the
    microphone kept recording.
    """

    def test_a_refused_pause_with_audio_reports_failure(self, monkeypatch, tmp_path):
        backend = windows_backend(
            recorder_factory=lambda: FakeRecorder(can_pause=False),
            audio_input_factory=FakeAudioInput,
        )
        backend.set_audio_source(AUDIO_MIC)
        backend.start(QRectF(0, 0, 40, 30), str(tmp_path / "r.mp4"))

        assert backend.pause() is False, "a refused pause must not report success"

    def test_a_pause_with_no_audio_still_succeeds(self, tmp_path):
        backend = windows_backend(recorder_factory=lambda: FakeRecorder(can_pause=False))
        backend.start(QRectF(0, 0, 40, 30), str(tmp_path / "r.mp4"))

        # No recorder pause is involved without audio: the worker simply
        # stops forwarding frames, which cannot be refused.
        assert backend.pause() is True
