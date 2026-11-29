"""Recording a whole screen: the capture wired straight to the recorder."""

from __future__ import annotations

from .pipeline import Destination, Factories, Pipeline, unwind_failed_start, wire_errors


class FullScreenPipeline(Pipeline):
    """One session, no interception.

    Leaves `QScreenCapture` on its default screen: with no rect there is
    nothing to locate, and the UI no longer reaches this path at all --
    "Full screen" resolves to the monitor under the cursor and comes through
    as an ordinary rect.
    """

    def __init__(
        self, factories: Factories, destination: Destination, audio_input, errors: list[str]
    ):
        super().__init__(destination, errors)
        self.session = factories.capture_session()
        self.screen_capture = factories.screen_capture()
        self.recorder = self._build_recorder(factories)
        self.audio_input = audio_input

    def start(self) -> None:
        wire_errors(self.screen_capture, self.recorder, self._errors)
        self.session.setScreenCapture(self.screen_capture)
        if self.audio_input is not None:
            self.session.setAudioInput(self.audio_input)
        self.session.setRecorder(self.recorder)
        self.screen_capture.setActive(True)
        self.recorder.record()

        if self._errors:
            unwind_failed_start(self.screen_capture, self.recorder, self._destination.path)
            raise RuntimeError(f"qt-native: {self._errors[0]}")

    def pause(self) -> bool:
        """`QMediaRecorder.pause()`, with `recorderState()` read back
        afterwards rather than trusting the call: Qt documents `pause()` as
        best-effort, silently doing nothing on a backend that can't honour
        it, and a caller that assumed success would show the bar as paused
        over a recording that never stopped.
        """
        self.recorder.pause()
        return self._is_paused()

    def resume(self) -> None:
        self.recorder.record()

    def stop(self) -> None:
        self.screen_capture.setActive(False)
        self.recorder.stop()
