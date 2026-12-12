"""Recording on Windows, through Qt's own screen capture and recorder."""

from __future__ import annotations

import subprocess

from PySide6.QtCore import QCoreApplication, QRectF, QThread
from PySide6.QtMultimedia import (
    QAudioInput,
    QMediaCaptureSession,
    QMediaDevices,
    QMediaFormat,
    QMediaRecorder,
    QScreenCapture,
    QVideoFrameInput,
    QVideoSink,
)

from snipux import platform
from snipux.i18n import tr

from . import stopping
from ..backend import RecordingBackend
from ..mp4 import mp4_is_finalised
from ..options import AUDIO_BOTH, AUDIO_MIC, AUDIO_OFF, AUDIO_SYSTEM
from .apart import SoundsApart
from .full_screen import FullScreenPipeline
from .pipeline import Audio, Destination, Factories, Pipeline
from .region import RegionPipeline
from .sound import SystemSound


def _default_microphone() -> QAudioInput:
    return QAudioInput(QMediaDevices.defaultAudioInput())


def _use_microphone(audio_input: QAudioInput, device_id: str) -> None:
    """The chosen device, or the default still where it has been unplugged."""
    for device in QMediaDevices.audioInputs():
        if bytes(device.id()).decode("utf-8", "replace") == device_id:
            audio_input.setDevice(device)
            return


class WindowsRecorderBackend(RecordingBackend):
    """Qt's `QScreenCapture` + `QMediaRecorder`, per the SNX-118 spike
    (measured on Windows 11, Qt 6.11) and `docs/design/recording.md`'s
    ticket 3.

    Two genuinely different paths, branching in `start()` on whether `rect`
    is given, not one pipeline with cropping made a no-op -- the acceptance
    criterion that full screen must not pay for interception has to be true
    structurally, not by a fast no-op branch inside a shared path:

    * **Full screen** (`rect is None`, `FullScreenPipeline`): one
      `QMediaCaptureSession` wiring `QScreenCapture` straight to
      `QMediaRecorder`. No `QVideoSink`, no `QVideoFrameInput`, no worker
      thread -- none of that machinery is even constructed.
    * **Region** (`RegionPipeline`): the spike's two-session design, one
      session intercepting frames and one encoding the cropped ones.

    `QScreenCapture` has no region support of its own (confirmed by the
    spike: no rect/crop/area method, it captures a whole `QScreen`), so the
    region path picks the screen the rect lies on -- `screen_for_rect()`
    -- points the capture at it, and crops out of that screen's own
    geometry and device-pixel ratio. It used to assume the primary screen
    for both, which recorded the wrong monitor's pixels for any region not
    on it.

    Deliberately does not read either of ticket 9's Settings rows the way
    `GnomeScreencastBackend` does. Frame rate: there is none to request.
    `QScreenCapture` delivers a frame when the screen changes, up to about
    30 a second, and each is written at its own capture time (see
    `RegionPipeline` for the measured numbers). Draw-cursor: `QScreenCapture`
    exposes no such toggle at all -- there is nothing here to wire it to,
    not an oversight.

    Every Qt object involved is built by a constructor-injectable factory
    (`screen_capture_factory`, `capture_session_factory`,
    `recorder_factory`, `video_sink_factory`, `video_frame_input_factory`,
    `thread_factory`), all defaulting to the real Qt classes, so tests can
    substitute fakes -- there is no way to make `QScreenCapture` produce a
    real frame stream under `QT_QPA_PLATFORM=offscreen` with no real
    desktop behind it, the same reason `GnomeScreencastBackend`'s tests
    replace `open_dbus_connection` rather than talk to a real session
    bus.
    """

    def __init__(
        self,
        screen_capture_factory=QScreenCapture,
        capture_session_factory=QMediaCaptureSession,
        recorder_factory=QMediaRecorder,
        video_sink_factory=QVideoSink,
        video_frame_input_factory=QVideoFrameInput,
        thread_factory=QThread,
        audio_input_factory=None,
        system_sound_factory=SystemSound,
        finalised_check=None,
        finalise_timeout_seconds: float = 2.0,
        stop_timeout_seconds: float = 10.0,
        ffmpeg_run=subprocess.run,
    ):
        self._factories = Factories(
            screen_capture=screen_capture_factory,
            capture_session=capture_session_factory,
            recorder=recorder_factory,
            video_sink=video_sink_factory,
            video_frame_input=video_frame_input_factory,
            thread=thread_factory,
        )
        self._audio_input_factory = audio_input_factory or _default_microphone
        self._system_sound_factory = system_sound_factory
        # What says the file stop() is about to hand back is whole, and how
        # long a recorder that has already stopped is given to make it so
        # -- see stopping.py. Injected like the factories above: a
        # fake recorder writes no file for the real check to read.
        self._finalised_check = finalised_check or mp4_is_finalised
        self._finalise_timeout_seconds = finalise_timeout_seconds
        # The file being written, for that check.
        self._path: str | None = None
        # How long stop() waits for the recorder to say it has stopped
        # before calling the recording incomplete. Measured on Windows 11
        # (Qt 6.11, 3s recordings up to 2560x1440) that takes 20-40ms; the
        # rest is room for a long recording on a slow disk, because running
        # out of it now fails the recording rather than passing it off as
        # finished.
        self._stop_timeout_seconds = stop_timeout_seconds
        # The recording in progress, if there is one; its sound, kept past
        # its end for `take_warning`; and, where it has both, each alone.
        self._pipeline: Pipeline | None = None
        self._system_sound: SystemSound | None = None
        self._apart = SoundsApart(ffmpeg_run)
        # Failures reported *after* start() returned. Both pipelines
        # check this list once, immediately after record(), which catches
        # only what Qt reported synchronously -- and the encoder failure
        # that mattered most did not arrive until later (see stop()).
        self._errors: list[str] = []

    def name(self) -> str:
        return "qt-native"

    def is_available(self) -> bool:
        return platform.is_windows()

    def unavailable_reason(self) -> str | None:
        return None if self.is_available() else "qt-native recording is Windows-only"

    # Both paths pause -- see `pause()`/`resume()` below for how each
    # actually does it.
    can_pause = True

    # The two are mixed in `SystemSound`, and kept apart by `apart.py`.
    mixes_sound = True

    # `QScreenCapture` takes one screen.
    records_whole_desktop = False
    takes_size_and_bitrate = True

    def _media_format(self) -> QMediaFormat:
        """MPEG4/H264, explicitly -- not left to default-construct.

        This exact combination is what the spike verified plays back with
        no external ffmpeg, using Qt's own bundled FFmpeg-backend media
        plugin. An unset/auto format is how a build would quietly stop
        being the thing the spike actually validated.
        """
        media_format = QMediaFormat(QMediaFormat.FileFormat.MPEG4)
        media_format.setVideoCodec(QMediaFormat.VideoCodec.H264)
        if self.audio_source != AUDIO_OFF:
            # Named for the same reason the video codec is: AAC in MP4 is
            # what plays everywhere, and a default Qt picks is a default Qt
            # can change.
            media_format.setAudioCodec(QMediaFormat.AudioCodec.AAC)
        return media_format

    def _build_audio(self, path: str) -> Audio:
        """What `audio_source` is recorded from.

        Raises rather than quietly recording without sound: the bar greys a
        source this machine cannot record (`Platform.
        audio_source_unavailable_reason`), so reaching here with one means
        something upstream went wrong, and a silent file would hide it.
        """
        if self.audio_source == AUDIO_OFF:
            return Audio()
        if self.audio_source == AUDIO_SYSTEM:
            return Audio(system=self._system_sound_factory())
        if self.audio_source == AUDIO_BOTH:
            return self._both_sounds(path)
        if self.audio_source != AUDIO_MIC:
            raise RuntimeError(
                f"qt-native: cannot record {self.audio_source!r} audio on Windows"
            )
        audio_input = self._audio_input_factory()
        if self.options.microphone:
            _use_microphone(audio_input, self.options.microphone)
        if audio_input.device().isNull():
            raise RuntimeError("qt-native: " + tr("no microphone to record from"))
        return Audio(microphone=audio_input)

    def _both_sounds(self, path: str) -> Audio:
        """The microphone heard beside the computer rather than handed to
        the recorder, which takes one sound: `SystemSound` mixes the two."""
        microphone = self.options.microphone
        return Audio(system=self._system_sound_factory(
            open_microphone=lambda: platform.current.open_microphone(microphone),
            apart=self._apart.beside(path),
        ))

    def start(self, rect: QRectF | None, path: str) -> str:
        """Returns `path` unchanged: unlike GNOME, `QMediaRecorder` writes
        exactly the file it is handed, so there is nothing to correct.
        """
        self._errors.clear()
        try:
            pipeline = self._build_pipeline(rect, path)
            pipeline.start()
        except Exception:
            self._apart.drop()
            raise
        self._pipeline = pipeline
        self._path = path
        return path

    def _build_pipeline(self, rect: QRectF | None, path: str) -> Pipeline:
        audio = self._build_audio(path)
        self._system_sound = audio.system
        destination = Destination(
            path, self._media_format(),
            self.options.video_size, self.options.video_bitrate_kbps,
        )
        if rect is None:
            return FullScreenPipeline(
                self._factories, destination, audio, self._errors
            )
        return RegionPipeline(
            rect, self._factories, destination, audio, self._errors
        )

    def take_warning(self) -> str | None:
        warning = self._apart.take_warning()
        if warning is not None or self._system_sound is None:
            return warning
        return self._system_sound.take_warning()

    def pause(self) -> bool:
        """Pause the recording in progress and report whether it actually
        did (`RecordingBackend.can_pause`'s contract)."""
        return self._pipeline is not None and self._pipeline.pause()

    def resume(self) -> None:
        """Resume a recording paused by `pause()`."""
        if self._pipeline is not None:
            self._pipeline.resume()

    def stop(self) -> None:
        """End the recording, and raise if the recorder reported a failure
        at any point -- not just in the instant after `record()`.

        Both start paths already check for a synchronous failure, but a
        recorder can fail well after `record()` returns and go on reporting
        `RecordingState` for a while before dropping to `StoppedState` on
        its own. That is not hypothetical: a cropped frame carrying a
        stream frame rate of 0 made Media Foundation's H264 encoder refuse
        to initialize on the *first* frame, and the whole failure surfaced
        as `ResourceError: Could not initialize encoder` some milliseconds
        after a `start()` that had already returned happily. The result was
        a 0-byte file, an app that showed a HUD counting up over a
        recording that did not exist, and a toast naming a file nobody had
        written. Whatever else is wrong, a recording that failed must not
        end quietly.
        """
        path = self._path
        self._tear_down(keep_file=True)

        if self._errors:
            failure = self._errors[0]
            self._errors = []
            self._apart.drop()
            raise RuntimeError(f"qt-native: {failure}")
        self._apart.put_in(path, self._system_sound)

    def discard(self) -> None:
        """End the recording to throw it away.

        The same teardown as `stop()` without either thing `stop()` does
        for the file's sake: no wait for it to be whole, and no report of
        what the encoder said about it -- the caller deletes it next.

        The wait for `StoppedState` stays. Until then the recorder has the
        file open, and Windows refuses to delete an open file; a recorder
        that never gets there is the one failure a discard still raises,
        because the caller's delete is about to fail.
        """
        stopped = self._tear_down(keep_file=False)
        self._errors = []
        self._apart.drop()
        if not stopped:
            raise RuntimeError(
                "qt-native: the recorder still has the file open, so it "
                "cannot be removed yet"
            )

    def _tear_down(self, *, keep_file: bool) -> bool:
        """Stop whichever path is live and let go of everything it built.
        Returns whether the recorder actually stopped."""
        stopped = True
        pipeline = self._pipeline
        if pipeline is not None:
            pipeline.stop()
            stopped = self._wait_for_stopped(pipeline.recorder, keep_file=keep_file)
        self._pipeline = None
        self._path = None
        return stopped

    def _wait_for_stopped(self, recorder, *, keep_file: bool) -> bool:
        """Block until `recorder` has stopped and, when `keep_file`, the
        file it wrote is whole. Returns whether the recorder stopped.

        Bounded rather than looped forever. A recorder that never reports
        `StoppedState` within `_stop_timeout_seconds`, or a file still not
        whole after the second wait, is recorded in `_errors`, which
        `stop()` raises from once the teardown is done: returning as
        though it had worked landed an unplayable file as a saved
        recording.
        """
        app = QCoreApplication.instance()
        if app is None:
            return True
        if not stopping.reached_stopped(app, recorder, self._stop_timeout_seconds):
            self._errors.append(tr(
                "the recorder had not finished writing the file after "
                "{seconds}s, so the recording may be incomplete",
                seconds=f"{self._stop_timeout_seconds:g}",
            ))
            return False
        if not keep_file or self._errors:
            # A file about to be deleted need not be whole. And where the
            # recorder already said what went wrong, a file it failed to
            # write is not going to become whole by waiting.
            return True
        if not stopping.became_whole(
            app, lambda: self._finalised_check(self._path), self._finalise_timeout_seconds
        ):
            self._errors.append(tr(
                "the recorder stopped without finishing the file, so the "
                "recording will not play"
            ))
        return True
