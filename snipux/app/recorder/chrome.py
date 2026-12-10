"""What a running recording puts on screen: its red outline, its bar, and
the camera bubble where there is one."""

from __future__ import annotations

from PySide6.QtCore import QElapsedTimer, QEventLoop, QRectF
from PySide6.QtWidgets import QApplication

from snipux import platform, setup_desktop
from snipux.app.notices import Notices
from snipux.app.recorder.bar import BarHost
from snipux.app.recorder.camera import CameraBubbleHost
from snipux.app.recorder.placement import screen_for
from snipux.app.screens import Screens
from snipux.flowbars import RegionFrame
from snipux.i18n import tr

# What the pill reads between the Start press and the recorder actually
# running. Not a clock: see `RecordingChrome._say_starting`.
_STARTING_LABEL = tr("Starting")

# How long to let the recording outline reach the screen before starting
# the backend anyway. It normally needs a frame or two; this only has to
# be long enough that a slow compositor is not mistaken for a stuck one.
_PAINT_BUDGET_MS = 150


class RecordingChrome:
    """The overlay took its own frame with it when it closed, so without the
    outline there is nothing on screen saying which region is live."""

    def __init__(
        self,
        bar: BarHost,
        screens: Screens,
        notices: Notices,
        camera: CameraBubbleHost,
    ):
        self._bar = bar
        self._screens = screens
        self._notices = notices
        self._camera = camera
        self.region_frame = RegionFrame()

    def show(self, rect: QRectF | None) -> None:
        """Everything the user should *see* the moment a recording starts.

        Nothing here touches the clock: the elapsed time must be measured
        from when the recording genuinely began, not from when its outline
        appeared.
        """
        if rect is None:
            self._clear_the_full_screen()
        else:
            self._frame(rect)
        if self._bar.widget is not None:
            self._say_starting()
        else:
            self._say_how_to_stop()
        # The outline was shown after the bubble and is kept on top as it
        # is; the bubble goes back over it, being what the video is of.
        self._camera.raise_()
        self._wait_until_painted(rect)

    def take_down(self, *, keep_bar: bool) -> None:
        # The outline goes whatever happens to the bar. It describes a
        # recording that is over, and `keep_bar=True` deliberately leaves
        # the bar standing afterwards -- hanging the outline off that would
        # leave a red rectangle around nothing until the bar timed out.
        self.region_frame.close()
        # The camera goes with the recording, whatever happens to the bar:
        # a face left floating over the desktop after Stop is the camera
        # still running for nothing.
        self._camera.close()
        if not keep_bar:
            self._bar.close()
        self._bar.is_clear_of_full_screen = False

    def _frame(self, rect: QRectF) -> None:
        if self.region_frame.is_showing() or self._prepare_frame(rect):
            self.region_frame.reveal()
        # The region filmed is the last one reframed, and the bar
        # was last placed for whatever the drag passed through. Where
        # nothing clear of it fits, the bar comes down rather than be filmed.
        if self._bar.widget is not None and not self._bar.follow(rect):
            self._bar.close()

    def _prepare_frame(self, rect: QRectF) -> bool:
        """Build and map the live boundary at its final position."""
        geometries = self._screens.geometries()
        single_frame = platform.current.uses_single_recording_frame_window()
        within = (
            screen_for(rect, geometries)
            if platform.current.places_windows()
            else None
        )
        self.region_frame.prepare_around(
            rect,
            within=within,
            single_window=single_frame,
        )
        if not platform.current.show_recording_frame(
            self.region_frame.widgets()
        ):
            self.region_frame.close()
            return False
        for strip in self.region_frame.widgets():
            platform.current.exclude_from_capture(strip)
        return True

    def _clear_the_full_screen(self) -> None:
        """A full-screen recording needs no outline, and has no "outside the
        recorded area" for the bar to sit in, so from here on it would film
        itself. It is shown while armed and counting -- nothing is being
        captured then -- and comes down at the exact moment that stops being
        true. The tray tooltip carries elapsed time from here."""
        if not self._bar.is_clear_of_full_screen:
            self._bar.close()

    def _say_starting(self) -> None:
        """"Starting", not "0:00". The button has been pressed and a
        control still offering to do the thing it is doing invites
        a second press -- but GNOME takes ~460ms to build its
        capture pipeline, and a clock reading 0:00 through that is
        a claim the recording has begun. It has not, so someone
        who starts performing on it loses the opening half second.
        """
        self._bar.widget.set_live(_STARTING_LABEL, size="")
        # No backend is running yet to ask `can_pause` of --
        # `LiveRecording.begin` restores the real answer the moment one is.
        self._bar.widget.set_pause_enabled(False)
        self._bar.reposition()

    def _say_how_to_stop(self) -> None:
        """No room for the bar, so no visible Stop: what is left is a tray
        icon, a tooltip counting up, and on GNOME the shell's own recording
        dot. Enough to notice a recording is running, not enough to do
        anything about it, so the one thing that cannot be worked out by
        looking is said out loud, once, naming the shortcut the user has."""
        why = (
            tr("the bar is hidden because it would be in the recording")
            if platform.current.places_windows()
            else tr("this desktop won't let Snipux keep a bar out of the recording")
        )
        self._notices.say(tr(
            "Recording. Press {shortcut} or use the tray to stop -- {why}.",
            shortcut=setup_desktop.load_shortcut(), why=why,
        ))

    def _wait_until_painted(self, rect: QRectF | None) -> None:
        """Showing a window maps it; it does not paint it. Both happen when
        the event loop next runs, and the very next thing the caller does
        is block it for a third of a second -- so without this the chrome
        would arrive no earlier than the recorder.

        Pumped until the strips are genuinely exposed rather than once:
        a single pass leaves seven separate always-on-top windows mapped
        but not yet on screen. Bounded, because a compositor that never
        exposes them must not stop the recording from starting.

        `QElapsedTimer`, not `time.monotonic()`: this budget has nothing
        to do with how long the recording has run, and reading the same
        clock the elapsed time is measured from entangles the two.
        """
        budget = QElapsedTimer()
        budget.start()
        while True:
            # User input excluded deliberately: this is a repaint, not an
            # opportunity to press Stop on a recording that has not started.
            QApplication.processEvents(
                QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
            )
            if rect is None or self.region_frame.is_exposed():
                break
            if budget.elapsed() >= _PAINT_BUDGET_MS:
                break
