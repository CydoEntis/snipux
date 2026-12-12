"""What both recording paths are: a screen capture feeding a recorder.

Each owns the Qt objects it built, for as long as the recording lasts.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSize, QUrl
from PySide6.QtMultimedia import QMediaFormat, QMediaRecorder

from .sound import SystemSound


@dataclass(frozen=True)
class Factories:
    """What builds each Qt object, so tests can substitute fakes."""

    screen_capture: Callable[[], Any]
    capture_session: Callable[[], Any]
    recorder: Callable[[], Any]
    video_sink: Callable[[], Any]
    video_frame_input: Callable[[], Any]
    thread: Callable[[], Any]


@dataclass(frozen=True)
class Destination:
    """What a recording is written to, and as."""

    path: str
    media_format: QMediaFormat
    # An instant replay's size in pixels and bitrate; unset for a normal
    # recording, which leaves both to Qt as it always has.
    video_size: tuple[int, int] | None = None
    video_bitrate_kbps: int = 0


@dataclass(frozen=True)
class Audio:
    """What a recording's sound comes from: one of these, or neither. With
    both sounds it is `system`, which mixes the microphone in itself."""

    microphone: Any = None
    system: SystemSound | None = None


class Pipeline(ABC):
    """One recording in progress. `errors` is the list both Qt objects
    report into, checked once by `start()` and again by whoever stops it."""

    screen_capture: Any
    recorder: Any

    def __init__(self, destination: Destination, audio: Audio, errors: list[str]):
        self._destination = destination
        self._errors = errors
        # Held for the recording's lifetime: a session does not keep its input
        # alive, and a collected one ends the audio track without a word.
        self.audio_input = audio.microphone
        self.system_sound = audio.system

    @abstractmethod
    def start(self) -> None:
        """Set it recording, or undo everything and raise."""

    @abstractmethod
    def pause(self) -> bool:
        """Pause, and report whether it actually did."""

    @abstractmethod
    def resume(self) -> None:
        """Resume what `pause()` paused."""

    @abstractmethod
    def stop(self) -> None:
        """Stop everything, the recorder last. It may take a moment more to
        say it has stopped (`stopping.py`)."""

    def _build_recorder(self, factories: Factories):
        recorder = factories.recorder()
        recorder.setMediaFormat(self._destination.media_format)
        recorder.setOutputLocation(QUrl.fromLocalFile(self._destination.path))
        if self._destination.video_size is not None:
            recorder.setVideoResolution(QSize(*self._destination.video_size))
        if self._destination.video_bitrate_kbps:
            recorder.setVideoBitRate(self._destination.video_bitrate_kbps * 1000)
        return recorder

    def _attach_audio(self, session) -> None:
        if self.audio_input is not None:
            session.setAudioInput(self.audio_input)
        if self.system_sound is not None:
            session.setAudioBufferInput(self.system_sound.buffer_input)
            # Early, so its device is open by the first frame.
            self.system_sound.start()

    def _finish_sound(self) -> None:
        """Before the recorder stops: it takes nothing afterwards."""
        if self.system_sound is not None:
            self.system_sound.finish()

    def _is_paused(self) -> bool:
        return self.recorder.recorderState() == QMediaRecorder.RecorderState.PausedState


def wire_errors(screen_capture, recorder, errors: list[str]) -> None:
    """Collect failures from `screen_capture` and `recorder` into
    `errors`, so a pipeline's `start()` can raise instead
    of returning normally on failure -- same shape as
    `GnomeScreencastBackend.start()` turning a `(success, filename)`
    reply into a `RuntimeError`.

    `QScreenCapture.errorOccurred` connects directly. `QMediaRecorder
    .errorOccurred` does not: connecting *anything* to it -- even a
    bare `print`, with no lambda involved -- raises `TypeError:
    connect() failed between (QMediaRecorder::Error,QString) and
    unislot()` in the Qt 6.11.1 QtMultimedia bindings it was found with,
    reproduced standalone and independent of the slot's own signature.
    That is a binding-level failure on Qt's side, not a mistake in the
    slot passed here, so the actual plan (wire the signal Qt exposes
    for "the recorder failed") is followed via `errorChanged` instead:
    a plain no-arg NOTIFY signal that connects fine and, confirmed by
    triggering a real recorder error, fires for the exact same
    underlying failure `errorOccurred` would have reported --
    `error()`/`errorString()` read back the same information
    `errorOccurred`'s arguments would have carried.
    """
    screen_capture.errorOccurred.connect(lambda _err, msg: errors.append(msg))

    def _on_recorder_error_changed() -> None:
        if recorder.error() != QMediaRecorder.Error.NoError:
            errors.append(recorder.errorString())

    recorder.errorChanged.connect(_on_recorder_error_changed)


def unwind_failed_start(screen_capture, recorder, path: str) -> None:
    """Put back what a failed start had already set in motion.

    A start that raises leaves three things behind if nobody unwinds
    them: a QScreenCapture still active and delivering frames, a
    QMediaRecorder that was told to record, and the file it had already
    opened at `path`. That file is the worst of the three -- Media
    Foundation writes its moov atom on stop, so an abandoned one is a
    sizeable unplayable stub sitting exactly where the user was told
    their recording would be.

    Every step is best-effort and reported rather than raised: this
    runs on the failure path, and a cleanup that raises would replace
    the real error with its own. `RecorderRegistry.start()` is waiting
    to try the next backend with the first error in hand.
    """
    for label, step in (
        ("stop the capture", lambda: screen_capture.setActive(False)),
        ("stop the recorder", lambda: recorder.stop()),
    ):
        try:
            step()
        except (RuntimeError, AttributeError) as exc:  # pragma: no cover - Qt teardown
            print(f"Note: could not {label} after a failed start: {exc}")
    try:
        Path(path).unlink(missing_ok=True)
    except OSError as exc:
        print(f"Note: could not remove the unfinished recording at {path}: {exc}")
