"""Recording a region: frames intercepted, cropped and encoded."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt

from .crop import rect_to_screen_pixels, screen_for_rect
from .pipeline import Audio, Destination, Factories, Pipeline, unwind_failed_start, wire_errors
from .region_worker import RegionCropWorker


class RegionPipeline(Pipeline):
    """The spike's two-session design. `QScreenCapture` -> `QVideoSink` on
    one session (interception only, never touches the recorder);
    `QVideoFrameInput` -> `QMediaRecorder` on a second session (encoding
    only, never touches the raw screen), with `RegionCropWorker` on its own
    `QThread` between them.

    `recorder.setVideoFrameRate()` is never called. The file's frame
    rate is whatever the frames' own timestamps make it: measured on
    Windows 11 (PyQt6 6.11.0), 28-30 frames a second while the screen
    is changing and about 10 while it is still, in a track whose
    timescale (119000 on a 119Hz monitor) comes from the stream frame
    rate each frame already carries.

    This used to measure the arrival rate over the first 15 frames and
    hand it to the recorder, about 0.6s after `record()`. That did
    nothing: the recorder reported the new value back (rounded to a
    whole number), and files recorded with and without the call had
    the same timescale and the same frame timing. Setting a rate
    *before* `record()` does reach the file -- it changes the
    timescale and nothing else -- but there is no real rate to give
    before a frame has arrived, and `QScreen.refreshRate()` is the
    display's nominal Hz, not what `QScreenCapture` delivers.
    """

    def __init__(
        self,
        rect: QRectF,
        factories: Factories,
        destination: Destination,
        audio: Audio,
        errors: list[str],
    ):
        super().__init__(destination, audio, errors)
        # The screen the region is on, not the primary one. These two
        # calls are a pair: `setScreen()` below decides which monitor's
        # pixels arrive, and this geometry/DPR decides where in them to
        # crop. Point them at different screens and the crop is taken at
        # the right offsets out of the wrong monitor -- which is what this
        # did, so a region dragged on a second display recorded the
        # primary one, and (since full screen became an ordinary rect)
        # so did "Full screen" on any non-primary monitor.
        self._screen = screen_for_rect(rect)
        pixel_rect = rect_to_screen_pixels(
            rect, QRectF(self._screen.geometry()), self._screen.devicePixelRatio()
        )

        self.capture_session = factories.capture_session()
        self.screen_capture = factories.screen_capture()
        self.video_sink = factories.video_sink()
        self.encode_session = factories.capture_session()
        self.frame_input = factories.video_frame_input()
        self.recorder = self._build_recorder(factories)
        self.worker = RegionCropWorker(
            self.frame_input, pixel_rect,
            on_first_frame=None if audio.system is None else audio.system.begin,
        )
        self.worker_thread = factories.thread()

    def start(self) -> None:
        wire_errors(self.screen_capture, self.recorder, self._errors)
        self._start_worker()
        self._wire_sessions()

        # Before setActive: an active capture is already delivering frames
        # from whichever screen it defaulted to, so setting it afterwards
        # would leak a few frames of the wrong monitor into the file.
        self.screen_capture.setScreen(self._screen)
        self.screen_capture.setActive(True)
        self.recorder.record()

        if self._errors:
            # Everything this method started, unwound in reverse -- the
            # worker thread was the only one being stopped, which left an
            # active QScreenCapture delivering frames to a recorder nobody
            # would stop, and a file at `path` that Media Foundation had
            # opened and never finalised: no moov atom, so unplayable and
            # zero use to anyone who found it. GnomeScreencastBackend's
            # _start_piece already unwinds this way.
            self._finish_sound()
            unwind_failed_start(self.screen_capture, self.recorder, self._destination.path)
            self._end_worker()
            raise RuntimeError(f"qt-native: {self._errors[0]}")

    def _start_worker(self) -> None:
        self.worker.moveToThread(self.worker_thread)
        # Explicit QueuedConnection rather than relying on Qt's implicit
        # auto-connect (which would already queue, since emitter and
        # worker end up on different threads) -- so a later refactor that
        # accidentally constructs the worker on the wrong thread doesn't
        # silently regress the crop back onto the delivery thread.
        self.video_sink.videoFrameChanged.connect(
            self.worker.on_frame, Qt.ConnectionType.QueuedConnection
        )
        self.frame_input.readyToSendVideoFrame.connect(
            self.worker.on_ready_to_send, Qt.ConnectionType.QueuedConnection
        )
        self.worker_thread.start()

    def _wire_sessions(self) -> None:
        self.capture_session.setScreenCapture(self.screen_capture)
        self.capture_session.setVideoSink(self.video_sink)
        self.encode_session.setVideoFrameInput(self.frame_input)
        # On the encoding session, beside the cropped frames: the capture
        # session only feeds the sink and never reaches a file.
        self._attach_audio(self.encode_session)
        self.encode_session.setRecorder(self.recorder)

    def _end_worker(self) -> None:
        self.worker_thread.quit()
        self.worker_thread.wait()

    def pause(self) -> bool:
        """Always succeeds without a microphone: the worker is the only
        thing standing between `QScreenCapture` and the encoder, so pausing
        it -- simply not forwarding frames -- can't be refused. The
        computer's own sound is paused the same way.
        """
        self.worker.pause()
        if self.system_sound is not None:
            self.system_sound.pause()
        if self.audio_input is None:
            return True
        # Verified for the same reason the full-screen path verifies: with
        # audio the recorder is genuinely paused, not merely starved of
        # frames, and Qt's pause() is documented as best-effort. Returning
        # True unchecked showed the bar as paused while the microphone kept
        # recording -- which is the one thing worse than a pause that
        # refuses.
        self.recorder.pause()
        return self._is_paused()

    def resume(self) -> None:
        if self.audio_input is not None:
            self.recorder.record()
        out_us = self.worker.resume()
        if self.system_sound is not None:
            self.system_sound.resume(out_us / 1_000_000)

    def stop(self) -> None:
        # Opposite order from start()'s wiring: stop new frames from
        # arriving first, then unwind the worker thread (so no crop is
        # left mid-flight when the recorder goes away), then hand over the
        # rest of the sound, then stop the recorder last. Stopping the recorder first would race a queued
        # frame still landing after encoding has ended.
        self.screen_capture.setActive(False)
        try:
            self.video_sink.videoFrameChanged.disconnect(self.worker.on_frame)
        except TypeError:
            pass  # already disconnected -- nothing left to do
        self._end_worker()
        self._finish_sound()
        self.recorder.stop()
