"""Starting a backend on what was armed -- the moment a recording stops
being a plan."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QRectF

from snipux import setup_desktop
from snipux.app.notices import Notices
from snipux.app.recorder.audio import AudioChoice
from snipux.app.recorder.bar import BarHost
from snipux.app.recorder.chrome import RecordingChrome
from snipux.app.recorder.live import LiveRecording
from snipux.app.recorder.state import ActiveRecording, RecordingState
from snipux.app.recorder.workers import RecorderStarter, wait_for
from snipux.app.snip.open_overlay import OpenOverlay
from snipux.i18n import tr
from snipux.recording import RecorderRegistry, RecordingError, RecordingOptions
from snipux.recording.frame_rate import frame_rate_for


class Starting:
    """`on_pending` is told what the user asked for while the backend was
    still starting."""

    def __init__(
        self,
        registry: RecorderRegistry | None,
        state: RecordingState,
        bar: BarHost,
        chrome: RecordingChrome,
        live: LiveRecording,
        overlay: OpenOverlay,
        audio: AudioChoice,
        notices: Notices,
        *,
        on_pending: Callable[[str], None],
    ):
        self._registry = registry
        self._state = state
        self._bar = bar
        self._chrome = chrome
        self._live = live
        self._overlay = overlay
        self._audio = audio
        self._notices = notices
        self._on_pending = on_pending
        # Told before the backend starts, so whatever else records the screen
        # with the same recorder (Instant replay) can give way.
        self.before_backend: Callable[[], None] = lambda: None

    def start(self) -> None:
        if self._state.armed is None:
            return
        self.before_backend()
        armed, self._state.armed = self._state.armed, None
        rect = self._take_over_from_the_overlay(armed.rect)

        # The chrome goes up BEFORE the backend, not after. Starting a GNOME
        # screencast is a blocking D-Bus round trip -- measured at ~340ms on
        # this session -- and putting the outline up afterwards left the
        # screen carrying neither the overlay nor the recording frame for a
        # third of a second, with the UI thread wedged so nothing repainted.
        # That reads exactly as reported: a stall, then a flash as
        # everything arrives at once.
        #
        # Safe because none of it is inside the recorded area: the boundary
        # draws from `left - thickness` outwards, and the bar is placed
        # outside the frame. The one thing that would be filmed -- the bar
        # during a full-screen recording -- is closed here too.
        self._chrome.show(rect)
        try:
            backend, written_to = self._start_backend(rect, armed.path)
        except Exception as exc:  # noqa: BLE001 - boundary: see below
            # `Exception`, not just `RecordingError`. The chrome went up
            # before this line, so anything that escapes here without being
            # caught leaves the red outline and a pill reading "Starting"
            # on screen for the rest of the session -- over a recording that
            # is not running, with no way to dismiss either. It is reported,
            # through the same channel a RecordingError would have used.
            self._give_up(armed.path, exc)
            return
        if written_to != armed.path:
            # The backend wrote somewhere else -- GNOME renames to
            # match the container it picked -- so the reserved
            # placeholder is an empty file nothing will ever write to.
            # Dropped here because the next crash sweep cannot tell it
            # apart from a recording genuinely cut short.
            Path(armed.path).unlink(missing_ok=True)
        self._state.active = ActiveRecording(backend, written_to, armed.after)
        self._live.begin(rect)
        pending, self._state.pending_request = self._state.pending_request, None
        if pending is not None:
            # Honoured now rather than leaving a recording running that the
            # user has already said they do not want.
            self._on_pending(pending)

    def _take_over_from_the_overlay(self, rect: QRectF | None) -> QRectF | None:
        """Swap the rail for the live bar, close the overlay, and return the
        region to record: the overlay has been up since the selection was
        committed so the region could still be reframed, so *it* holds the
        rect that matters -- not the one handed over at commit. Reading the
        one from commit would film the rectangle first dragged and make the
        ready stage's handles a lie.
        """
        overlay = self._overlay.window
        if overlay is not None and rect is not None:
            reframed = overlay.absolute_selection()
            if reframed is not None:
                rect = reframed
        self._bar.go_live(rect)
        if overlay is None:
            return rect
        # The overlay is a frozen, dimmed copy of this monitor. Fade its
        # chrome while leaving those pixels in place, then close the now
        # clean surface; removing the dimmed surface directly reads as a
        # whole-screen flash even when Hyprland maps every live control
        # at its final geometry.
        overlay.prepare_recording_handoff()
        # Down before the backend starts: from here the frozen frame it
        # paints would be what gets filmed.
        overlay.close()
        return rect

    def _give_up(self, path: str, exc: Exception) -> None:
        # Nothing was ever written to this placeholder path: a start that
        # never happened at all, not a discarded recording to clean up.
        Path(path).unlink(missing_ok=True)
        self._live.take_down()
        self._notices.say(
            str(exc) if isinstance(exc, RecordingError)
            else tr("Could not start recording: {error}", error=exc)
        )

    def _start_backend(self, rect: QRectF | None, path: str) -> tuple:
        """`registry.start()`, with the interface still alive while it runs
        where that is safe.

        Re-entrancy is `state.starting`'s job: the two things a user can
        reach in half a second, the shortcut and the bar's Stop, both check
        it, and what they asked for is remembered rather than dropped.
        """
        audio = self._audio.recordable()
        # Read here, per recording, and handed down: the recorders are
        # backends and do not read config themselves.
        options = RecordingOptions(
            frame_rate=frame_rate_for(setup_desktop.load_recording_frame_rate(), rect),
            draw_cursor=setup_desktop.load_recording_draw_cursor(),
            microphone=self._audio.recordable_microphone(),
        )
        # Only when every backend that could run says it is safe. The
        # Windows recorder builds a QScreenCapture, a QMediaCaptureSession
        # and a QMediaRecorder in start(); created on a worker thread, they
        # refuse everything stop() later asks of them from the UI thread.
        # It also has no measured need for this -- the delay being fixed is
        # GNOME's D-Bus round trip, which Qt's local objects do not pay.
        if not all(
            backend.starts_off_thread for backend in self._registry.available()
        ):
            return self._registry.start(rect, path, audio, options)

        starter = RecorderStarter(self._registry, rect, path, audio, options)
        self._state.starting = True
        self._state.pending_request = None
        try:
            wait_for(starter)
        finally:
            self._state.starting = False
        return starter.result
