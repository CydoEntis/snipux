"""The capture delay: off the screen, a countdown, and a second grab.

The grab goes through the same registry as the first, and replaces the
frame of the same window, so the tool, its style and the mode are as the
user left them.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QTimer

from snipux import design, log
from snipux.capture import BackendRegistry, CaptureError, Frame
from snipux.overlay import monitors
from snipux.overlay.part import OverlayPart
from snipux.overlaychrome import DelayCountdown
from snipux.webui import paint_with_entis


class DelayedCapture(OverlayPart):
    # How long the countdown gets to leave the screen before the grab. Longer
    # than Mutter takes to fade a window out (150 ms), the slowest there is.
    _COUNTDOWN_CLEAR_MS = 200

    def __init__(self, window, registry: BackendRegistry | None):
        super().__init__(window)
        self.registry = registry if registry is not None else BackendRegistry()
        self.delay: str = design.tokens.DELAYS[0]
        # Whether the frame on screen is one a delay was already waited out
        # for. A drag on it is the snip, not a reason to wait again.
        self.waited = False
        self.remaining = 0
        self._mode: str | None = None
        self._region: QRectF | None = None
        # Built on the first delay: the countdown is a top-level window of
        # its own, and few snips ever need one.
        self.countdown: DelayCountdown | None = None
        self.timer: QTimer | None = None
        # The pause between the countdown going and the grab.
        self.clear_timer: QTimer | None = None

    def start(self, mode: str, region: QRectF | None = None) -> None:
        """Take the overlay off the screen, synchronously, and start counting.

        `mode` is dispatched again over the fresh frame. `region` is a rectangle
        already dragged out, absolute -- the window may come back over a frame
        with another origin -- and is committed in place of the mode.
        """
        window = self.window
        self._mode = mode
        self._region = region
        self.remaining = int(self.delay.rstrip("s"))
        window.session.hide_others()
        window.hide()
        self._build()
        self.countdown.set_seconds_remaining(self.remaining)
        # On the monitor being worked on, not the middle of the virtual
        # desktop this window spans: on a staggered desk that middle can be
        # a gap, and with a monitor mounted above two others it is the one
        # corner all three share, splitting the countdown across them.
        # Absolute, because the countdown is a top-level window of its own.
        self.countdown.show_centered_on(window.placement.monitor().toRect())
        self.timer.start()

    def _build(self) -> None:
        if self.countdown is None:
            self.countdown = DelayCountdown()
            paint_with_entis(self.countdown)
        if self.timer is not None:
            return
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._tick)
        self.clear_timer = QTimer(self)
        self.clear_timer.setSingleShot(True)
        self.clear_timer.setInterval(self._COUNTDOWN_CLEAR_MS)
        self.clear_timer.timeout.connect(self.finish)

    def _tick(self) -> None:
        """One second of the countdown."""
        self.remaining -= 1
        if self.remaining <= 0:
            self.timer.stop()
            self.countdown.hide()
            # Not straight on to the grab: hiding is a request, and the
            # compositor still has the countdown on screen -- fading it out,
            # on GNOME -- when this returns. It was in the picture.
            self.clear_timer.start()
            return
        self.countdown.set_seconds_remaining(self.remaining)

    def finish(self) -> None:
        """Grab again, and open over the fresh frame."""
        try:
            self._reopen()
        except Exception:
            # Hidden, and still the app's open snip, this window turned
            # every later hotkey press into revealing nothing. Ending it
            # frees the next snip; the error goes on to the crash log.
            self.window.close()
            raise

    @property
    def counting_down(self) -> bool:
        """Hidden on purpose, waiting out the capture delay -- or the moment
        after it that the countdown takes to leave the screen."""
        return self.timer is not None and (
            self.timer.isActive() or self.clear_timer.isActive()
        )

    def _reopen(self) -> None:
        window = self.window
        region, self._region = self._region, None
        try:
            frame = self.registry.capture()
        except CaptureError as exc:
            self._reopen_unchanged(exc, region)
            return
        self.waited = True
        try:
            frame = window.session.restore_others(frame) or frame
        except monitors.MonitorGone as exc:
            log.note(f"Note: the delayed snip was closed: {exc}")
            window.close()
            return
        if self._mode == design.tokens.ACTIVE_WINDOW_MODE:
            # While this window is still hidden, to match the fresh frame.
            window.picking.ask_again_for_active_window()
        self._open_over(frame, region)

    def _reopen_unchanged(self, error: CaptureError, region: QRectF | None) -> None:
        """Back over the old frame, saying why, rather than leave the user
        with no overlay and no explanation."""
        window = self.window
        window.session.restore_others(None)
        if region is not None:
            # Dragged out but never committed, over a picture that was not
            # the one asked for.
            window.set_selection(None)
        window.showing.show_again()
        window.notices.say("timer", str(error))

    def _open_over(self, frame: Frame, region: QRectF | None) -> None:
        window = self.window
        window.replace_frame(frame)
        window.showing.show_again()
        if region is not None:
            window.commit_selection(window.desk.to_local_rect(region).toRect())
        else:
            window.picking.dispatch(self._mode)

    def set_delay(self, delay: str) -> None:
        """One delay, set from the capture dropdown or the bar's popover, and shown on
        both. Seeding the other comes straight back here with the value just
        stored, which the early return ends.
        """
        if delay == self.delay:
            return
        self.delay = delay
        self.waited = False
        self.window.chooser.set_delay(delay)
        self.window.menus.capture.set_delay(delay)
