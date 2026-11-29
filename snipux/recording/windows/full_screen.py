"""Recording a whole screen: the capture wired straight to the recorder."""

from __future__ import annotations

import time

from .pipeline import Audio, Destination, Factories, Pipeline, unwind_failed_start, wire_errors


class FullScreenPipeline(Pipeline):
    """One session, no interception.

    Leaves `QScreenCapture` on its default screen: with no rect there is
    nothing to locate, and the UI no longer reaches this path at all --
    "Full screen" resolves to the monitor under the cursor and comes through
    as an ordinary rect.
    """

    def __init__(
        self, factories: Factories, destination: Destination, audio: Audio, errors: list[str]
    ):
        super().__init__(destination, audio, errors)
        self.session = factories.capture_session()
        self.screen_capture = factories.screen_capture()
        self.recorder = self._build_recorder(factories)

    def start(self) -> None:
        wire_errors(self.screen_capture, self.recorder, self._errors)
        self.session.setScreenCapture(self.screen_capture)
        self._attach_audio(self.session)
        self.session.setRecorder(self.recorder)
        self.screen_capture.setActive(True)
        self.recorder.record()

        if self._errors:
            self._finish_sound()
            unwind_failed_start(self.screen_capture, self.recorder, self._destination.path)
            raise RuntimeError(f"qt-native: {self._errors[0]}")
        if self.system_sound is not None:
            # No frame is seen on this path, so the first one is taken to
            # be now: within a frame or two of when it is.
            self.system_sound.begin(time.perf_counter())

    def pause(self) -> bool:
        """`QMediaRecorder.pause()`, with `recorderState()` read back
        afterwards rather than trusting the call: Qt documents `pause()` as
        best-effort, silently doing nothing on a backend that can't honour
        it, and a caller that assumed success would show the bar as paused
        over a recording that never stopped.
        """
        if self.system_sound is not None:
            self.system_sound.pause()
            self.system_sound.flush()
        self.recorder.pause()
        paused = self._is_paused()
        if not paused and self.system_sound is not None:
            self.system_sound.resume(0.0)
        return paused

    def resume(self) -> None:
        self.recorder.record()
        if self.system_sound is not None:
            self.system_sound.resume()

    def stop(self) -> None:
        self.screen_capture.setActive(False)
        self._finish_sound()
        self.recorder.stop()
