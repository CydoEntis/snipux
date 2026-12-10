"""Choosing a recording, before anything is recorded."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QRectF

from snipux import design
from snipux.app.notices import Notices
from snipux.app.recorder import takes
from snipux.app.recorder.bar import BarHost
from snipux.app.recorder.countdown import Countdown
from snipux.app.recorder.live import LiveRecording
from snipux.app.recorder.state import ArmedRecording, RecordingState
from snipux.app.snip.open_overlay import OpenOverlay
from snipux.config.recording import load_recording_delay
from snipux.i18n import tr


class Arming:
    """Committing a selection used to start the backend on the spot, so
    there was no moment between "I have chosen what to record" and "it is
    recording", and the opening seconds of every recording were of the user
    getting ready. This is that moment. `start` is the end of it."""

    def __init__(
        self,
        state: RecordingState,
        bar: BarHost,
        countdown: Countdown,
        live: LiveRecording,
        overlay: OpenOverlay,
        notices: Notices,
        *,
        start: Callable[[], None],
    ):
        self._state = state
        self._bar = bar
        self._countdown = countdown
        self._live = live
        self._overlay = overlay
        self._notices = notices
        self._start = start

    @property
    def in_progress(self) -> bool:
        return self._state.armed is not None or self._countdown.is_running

    def arm(self, rect: QRectF | None, delay: str, after: str) -> bool:
        """Offer to record `rect` (absolute logical virtual-desktop
        coordinates, or None for the whole desktop).

        `delay` is carried unparsed -- `design.tokens.DELAYS` values -- and
        only turned into seconds in `begin()`. "No delay" asks for none in
        particular, so the one last picked on the rail applies. `after` is
        one of `tokens.RECORDING_AFTER`'s ids.

        Returns whether the recording was armed. False is a refusal, already
        reported: the overlay has marked itself armed by the time it asks,
        and has to be told to stand down.
        """
        if self.in_progress or self._state.active is not None:
            # The overlay closes right after a commit, so a second press of
            # the shortcut sails through the guard against a second overlay
            # and lands here. Overwriting what is in flight would strand it.
            self._notices.say(tr(
                "Snipux is already recording, or about to start -- finish that "
                "recording before starting another."
            ))
            return False
        try:
            path = _reserve_a_file()
        except OSError as exc:
            self._notices.say(tr("Could not start recording: {error}", error=exc))
            return False

        if delay == design.tokens.DELAY_DEFAULT:
            delay = load_recording_delay()
        self._state.armed = ArmedRecording(rect, delay, after, path)
        self._bar.show_ready(self._state.armed)
        return True

    def reframe(self, rect: QRectF) -> None:
        """The armed region was reframed on the overlay: take the rail and
        a running count with it."""
        if self._state.armed is None or self._state.armed.rect is None:
            # A full-screen recording has no region to follow.
            return
        self._state.armed = self._state.armed._replace(rect=rect)
        self._countdown.follow(rect)
        if self._bar.rail is not None and self._bar.follow(rect):
            self._bar.reposition()

    def reselect(self) -> None:
        """Abandon an armed region so the same overlay can choose another."""
        self._abandon()
        self._live.take_down()

    def begin(self) -> None:
        """Take an armed recording to the countdown, or straight to
        recording when no delay is set.

        "No delay" means exactly that.
        """
        if self._state.armed is None:
            return
        # A countdown already running means Start has been pressed once
        # already: pressing it again must not build a second timer over
        # the first, which would strand the first one still counting
        # towards a recording nothing holds a handle to.
        if self._countdown.is_running:
            return
        delay = self._state.armed.delay
        if delay == design.tokens.DELAYS[0]:
            self._start()
            return
        self._countdown.begin(int(delay.rstrip("s")), self._state.armed.rect)

    def cancel(self) -> None:
        """Throw away an armed or counting-down recording without ever
        starting a backend.

        Nothing has been recorded, so there is nothing to land and nothing
        to report but the cancellation itself.
        """
        if self._state.armed is None:
            return
        armed, self._state.armed = self._state.armed, None
        if self._overlay.window is not None:
            self._overlay.window.close()
        self._countdown.stop()
        _release(armed)
        self._live.take_down()
        self._notices.say(tr("Recording cancelled."))

    def stop_count(self) -> None:
        """Esc during the count: back to the rail, still armed."""
        if not self._countdown.is_running:
            return
        self._countdown.take_down()
        if self._bar.rail is not None:
            self._bar.rail.set_ready()
        self._sync_the_overlay()

    def show_count(self, seconds: int) -> None:
        if self._bar.widget is not None:
            self._bar.widget.set_counting(seconds)
            self._bar.reposition()
            self._sync_the_overlay()

    def _sync_the_overlay(self) -> None:
        """The top bar is away for as long as the count runs."""
        if self._overlay.window is not None:
            self._overlay.window.choosing.sync()

    def _abandon(self) -> None:
        if self._state.armed is not None:
            _release(self._state.armed)
            self._state.armed = None


def _reserve_a_file() -> str:
    """Somewhere for the backend to write: the one dedicated folder that the
    next launch knows to sweep if this process dies first. Reserved at arm
    time rather than at start so that a recording which is armed and then
    cancelled leaves nothing behind but a file that sweep would collect."""
    reserved = tempfile.NamedTemporaryFile(
        suffix=".mp4", delete=False, dir=str(takes.recording_temp_dir())
    )
    reserved.close()
    return reserved.name


def _release(armed: ArmedRecording) -> None:
    """Delete the reserved file here rather than leave it for the next
    crash sweep, which cannot tell an abandoned reservation from a recording
    genuinely cut short."""
    Path(armed.path).unlink(missing_ok=True)
