"""A recording while it runs: its clock, its pause, and the things that end
it without being asked."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QRectF, QTimer

from snipux import design
from snipux.app.notices import Notices
from snipux.app.recorder.bar import BarHost
from snipux.app.recorder.chrome import RecordingChrome
from snipux.app.recorder.clock import RecordingClock
from snipux.app.recorder.countdown import Countdown
from snipux.app.recorder.level import MicLevel
from snipux.app.recorder.state import RecordingState
from snipux.app.recorder.taps import TapWatch
from snipux.app.recorder.termination import TerminationWatch
from snipux.app.screens import Screens
from snipux.app.tray.recording_status import RecordingStatus
from snipux.i18n import tr


class LiveRecording:
    """Ticks once a second. `stop` is the whole of stopping a recording, as
    the bar's own Stop would."""

    def __init__(
        self,
        state: RecordingState,
        bar: BarHost,
        chrome: RecordingChrome,
        countdown: Countdown,
        tray: RecordingStatus,
        notices: Notices,
        termination: TerminationWatch,
        screens: Screens,
        *,
        disk_usage: Callable[[str], object],
        stop: Callable[..., None],
    ):
        self._state = state
        self._bar = bar
        self._chrome = chrome
        self._countdown = countdown
        self._tray = tray
        self._notices = notices
        self._termination = termination
        # Injected, so a test can fake low free space without a real disk.
        self._disk_usage = disk_usage
        self._stop = stop
        self.clock = RecordingClock()
        self.taps = TapWatch(self.clock, screens)
        self.level = MicLevel()
        self.level.changed.connect(self._show_level)
        # Parentless: this attribute's own strong reference keeps it alive.
        self.timer: QTimer | None = None

    def begin(self, rect: QRectF | None) -> None:
        """Start the clock and flip the tray, once a backend really has
        started. What the user *sees* went up earlier, in `RecordingChrome`.
        """
        self.clock.start()
        self.taps.start(rect)
        self._enable_pause()
        self._listen()

        self.timer = QTimer()
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self._termination.start()
        self._tray.started()

        # Ticked once immediately, not just on the timer's first firing a
        # second from now -- a recording stopped inside that first second
        # should still have shown 0:00 somewhere, not nothing at all.
        self.tick()

    def take_down(self, *, keep_bar: bool = False) -> None:
        """Undo everything a recording, or one only armed, brought up.

        Before the backend's stop and whether or not that goes on to
        succeed: the stop control should feel instant even though the call
        behind it may still be draining for a few seconds.
        """
        if self.timer is not None:
            self.timer.stop()
            self.timer = None
        # Belt and braces: a stop arriving while a countdown is somehow
        # still running must not leave that timer to fire into a
        # torn-down recording.
        self._countdown.take_down()
        self.level.stop()
        self.taps.stop()
        self._chrome.take_down(keep_bar=keep_bar)
        self.clock.reset()
        self._tray.ended()

    def tick(self) -> None:
        """Push the current elapsed time to every surface that shows it: the
        tray tooltip and the bar's own label, and stdout where there is
        neither, so that combination is never silent.
        """
        self.report_warning()
        # A recorder that has died is not recording, whatever the clock
        # says. Nothing used to look: the bar went on counting until Stop,
        # which then called the wreckage a saved recording.
        active = self._state.active
        if active is not None and not active.backend.is_running():
            self._stop()
            return
        text = self.clock.elapsed_text()
        self._tray.show_elapsed(tr("Paused · {time}", time=text) if self.clock.is_paused else text)
        if self._bar.widget is not None:
            self._show_on_bar(text)
        elif not self._tray.is_visible:
            print(f"Snipux is recording -- {text}")

        self._check_disk_space()

    def toggle_pause(self) -> None:
        """The bar's own Pause/Resume control -- one signal for both.

        A click reaching here with no active recording (the Starting
        window) is a no-op, and so is one during a stop: that owns the
        backend until it reports back, and a pause from here would race it.
        """
        if self._state.active is None or self._state.stopping:
            return
        backend = self._state.active.backend
        changed = self._resume(backend) if self.clock.is_paused else self._pause(backend)
        if changed and self._bar.widget is not None:
            self._show_on_bar(self.clock.elapsed_text())

    def report_warning(self) -> None:
        if self._state.active is None:
            return
        warning = self._state.active.backend.take_warning()
        if warning is not None:
            self._notices.say(warning)

    def _enable_pause(self) -> None:
        """The real answer, from the backend that actually started -- the
        chrome could only grey this, since nothing had started yet to ask."""
        if self._bar.widget is None or self._state.active is None:
            return
        backend = self._state.active.backend
        self._bar.widget.set_pause_enabled(
            backend.can_pause,
            "" if backend.can_pause else (backend.pause_unavailable_reason() or ""),
        )

    def _listen(self) -> None:
        """For the bar's meter, where there is a bar and the microphone is
        being recorded."""
        device = self._bar.recorded_microphone()
        if self._bar.widget is not None and device is not None:
            self.level.start(device)

    def _show_level(self, levels: list[float] | None) -> None:
        if self._bar.widget is not None and self._bar.rail is None:
            self._bar.widget.set_levels(levels)

    def _show_on_bar(self, text: str) -> None:
        if self.clock.is_paused:
            # `set_live` would also reset the Pause control back to
            # "Pause" -- `set_paused` is the one call that only moves
            # the clock and grows the Resume label's own count.
            self._bar.widget.set_paused(text, self.clock.pause_text())
        else:
            self._bar.widget.set_live(text, size=self._size_text())
        self._bar.reposition()

    def _size_text(self) -> str:
        """How big the file has got, read from it as it grows rather than
        estimated -- the one number that answers "is this actually recording
        anything", which a clock counting up on its own does not.
        """
        if self._state.active is None:
            return ""
        try:
            megabytes = Path(self._state.active.path).stat().st_size / (1024 * 1024)
        except OSError:
            return ""
        return tr("{size} MB", size=f"{megabytes:.1f}")

    def _pause(self, backend) -> bool:
        try:
            paused = backend.pause()
        except Exception as exc:  # noqa: BLE001 - reported, not swallowed
            # On GNOME a pause ends a piece, and a screencast that has
            # died cannot be ended. There is nothing left running.
            self._notices.say(tr("Pausing the recording failed: {error}", error=exc))
            self._stop()
            return False
        if not paused:
            # Qt's own `QMediaRecorder.pause()` is allowed to do nothing
            # where the backend beneath it can't honour it, and the backend
            # checked: still recording, said so, never shown as paused.
            self._notices.say(tr("This recording can't be paused."))
            return False
        self.clock.pause()
        return True

    def _resume(self, backend) -> bool:
        try:
            backend.resume()
        except Exception as exc:  # noqa: BLE001 - reported, not swallowed
            # On Linux a resume starts a new piece, which can fail like
            # any start. Everything before the pause is intact, so it is
            # stopped and kept rather than left paused on nothing.
            self._notices.say(tr("Resuming the recording failed: {error}", error=exc))
            self._stop()
            return False
        self.clock.resume()
        return True

    def _check_disk_space(self) -> None:
        """Stop if the filesystem the temp file is actually growing on is
        nearly full -- the temp dir's and not the save folder's, which is
        where the *finished* file ends up and routinely a different, larger
        filesystem.

        A failure to ask is a silent no-op: a recording can't be active
        without that folder, so it would mean something stranger than "not
        there yet".
        """
        if self._state.active is None:
            return
        try:
            free = self._disk_usage(str(Path(self._state.active.path).parent)).free
        except OSError:
            return
        if free >= design.tokens.RECORDING_MIN_FREE_BYTES:
            return
        self._stop(reason=tr("Recording stopped: running low on disk space."))
