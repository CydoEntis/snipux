"""Instant replay's buffer, running or not, and everything that starts,
holds and stops it."""

from __future__ import annotations

from functools import partial
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from snipux import setup_desktop
from snipux.app.notices import Notices
from snipux.app.replay.folders import buffer_folder, empty_buffer_folders
from snipux.app.replay.runner import BufferRunner, Then
from snipux.app.replay.target import at_monitor_rate, read_settings, target_for
from snipux.i18n import tr
from snipux.pro import is_unlocked
from snipux.recording import RecorderRegistry
from snipux.replay import ReplayBuffer, Snapshot, buffer_for

# How often one that keeps its own replay is asked whether it still runs.
_CHECK_SECONDS = 5
# Stopping a recorder is given this long before quitting goes on without it.
_STOP_SECONDS = 15


class Buffering(QObject):
    """`changed` is said whenever it starts or stops, for the tray."""

    changed = Signal()

    def __init__(
        self,
        recorders: Callable[[], RecorderRegistry | None],
        notices: Notices,
        *,
        make_buffer: Callable[[RecorderRegistry | None], ReplayBuffer | None] = buffer_for,
        make_runner: Callable[[bool], BufferRunner] = BufferRunner,
        folder=buffer_folder,
        empty=empty_buffer_folders,
    ):
        super().__init__()
        self._recorders = recorders
        self._notices = notices
        self._make_buffer = make_buffer
        self._make_runner = make_runner
        self._folder = folder
        self._empty = empty
        self.buffer: ReplayBuffer | None = None
        self._runner: BufferRunner | None = None
        self.held = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    @property
    def is_on(self) -> bool:
        return self.buffer is not None

    def why_not(self) -> str | None:
        """Why it cannot run on this computer, or None where it can."""
        buffer = self._make_buffer(self._recorders())
        if buffer is None:
            return tr("Snipux has no way to record the screen here.")
        return None if buffer.is_available() else buffer.unavailable_reason()

    def apply_settings(self) -> None:
        """Start, restart with what changed, or stop, as Settings says."""
        self.stop()
        if setup_desktop.load_replay_enabled():
            self.start()

    def start(self) -> None:
        # Quietly: this runs at login and on every settings change, and the
        # card is for something the user just asked for.
        if self.buffer is not None or not is_unlocked("instant_replay"):
            return
        buffer = self._make_buffer(self._recorders())
        if buffer is None or not buffer.is_available():
            self._refuse(self.why_not())
            return
        settings = read_settings()
        target = target_for(settings.monitor, buffer.records_all_monitors)
        try:
            folder = self._folder()
        except OSError as exc:
            self._refuse(str(exc))
            return
        if target is None:
            self._refuse(tr("There is no screen to record."))
            return
        settings = at_monitor_rate(settings, target)
        self.buffer, self.held = buffer, False
        self._runner = self._make_runner(buffer.off_thread)
        self._runner.run(partial(buffer.start, settings, target, folder), self._on_started)
        # On from here: the recorder may already be running.
        self.changed.emit()

    def _on_started(self, _result, error: Exception | None) -> None:
        if error is not None:
            self._fail(error)
            return
        if self.buffer is not None:
            seconds = self.buffer.segment_seconds or _CHECK_SECONDS
            self._timer.start(round(seconds * 1000))

    def _tick(self) -> None:
        buffer = self.buffer
        if buffer is None or self.held:
            return
        self._runner.run(partial(_roll_and_check, buffer), self._after_tick)

    def _after_tick(self, running, error: Exception | None) -> None:
        if error is not None:
            self._notices.warn(tr("Instant replay: {problem}", problem=error))
        elif running is False and not self.held:
            self._fail(tr("the recorder stopped by itself"))

    def hold(self) -> None:
        """A normal recording is starting with the same recorder."""
        buffer = self.buffer
        if buffer is None or self.held or not buffer.clashes_with_recording:
            return
        self.held = True
        self._runner.wait(buffer.hold, _STOP_SECONDS)

    def release(self) -> None:
        if self.buffer is not None and self.held:
            self.held = False
            self._runner.run(self.buffer.release, self._after_tick)

    def buffered_seconds(self) -> float:
        return 0.0 if self.buffer is None else self.buffer.buffered_seconds()

    def snapshot(self, then: Then) -> None:
        self._runner.run(self.buffer.snapshot, then)

    def join(self, snapshot: Snapshot, seconds: float, then: Then) -> None:
        self._runner.run(partial(self.buffer.join, snapshot, seconds), then)

    def stop(self) -> None:
        """Stop recording and delete the buffer."""
        buffer, runner = self.buffer, self._runner
        self.buffer = self._runner = None
        self.held = False
        self._timer.stop()
        if buffer is not None:
            runner.wait(buffer.stop, _STOP_SECONDS)
            runner.stop()
        self._empty()
        if buffer is not None:
            self.changed.emit()

    def _fail(self, error) -> None:
        self.stop()
        self._notices.warn(tr("Instant replay stopped: {problem}", problem=error))

    def _refuse(self, reason: str | None) -> None:
        self._notices.warn(tr("Instant replay cannot start: {problem}", problem=reason))


def _roll_and_check(buffer: ReplayBuffer) -> bool:
    if buffer.segment_seconds:
        buffer.roll()
    return buffer.is_running()
