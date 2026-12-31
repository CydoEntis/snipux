"""The count between pressing Record and recording."""

from __future__ import annotations

from typing import Callable

import shiboken6
from PySide6.QtCore import QRectF, QTimer

from snipux import platform
from snipux.app.snip.open_overlay import OpenOverlay
from snipux.flowbars import CountdownNumeral
from snipux.webui import paint_with_entis


class Countdown:
    """The seconds left, and the numeral showing them *inside* the region.

    Inside is where the user is already looking: they are watching the thing
    about to be filmed. The rail and the top bar are away while it counts.
    """

    def __init__(
        self,
        overlay: OpenOverlay,
        on_second: Callable[[int], None],
        on_done: Callable[[], None],
    ):
        self._overlay = overlay
        self._on_second = on_second
        self._on_done = on_done
        self._remaining = 0
        # Parentless: dropping the reference is what disposes of it, and it
        # doubles as the "is a countdown running" flag.
        self._timer: QTimer | None = None
        self._numeral: CountdownNumeral | None = None

    @property
    def is_running(self) -> bool:
        return self._timer is not None

    def begin(self, seconds: int, rect: QRectF | None) -> None:
        self._remaining = seconds
        self._on_second(seconds)
        self._show_numeral(rect)
        self._timer = QTimer()
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def follow(self, rect: QRectF) -> None:
        """The region was reframed mid-count: stay inside it."""
        if self._has_numeral():
            self._centre_on(rect)

    def stop(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            self._timer = None
        self._remaining = 0

    def take_down(self) -> None:
        self.stop()
        if self._has_numeral():
            self._numeral.close()
        self._numeral = None

    def _tick(self) -> None:
        self._remaining -= 1
        if self._remaining <= 0:
            # The numeral too: left up, it is in the recording.
            self.take_down()
            self._on_done()
            return
        self._on_second(self._remaining)
        if self._has_numeral():
            self._numeral.set_seconds(self._remaining)

    def _show_numeral(self, rect: QRectF | None) -> None:
        overlay = self._overlay.window
        if overlay is not None and not overlay.isVisible():
            overlay = None
        if rect is None:
            # A full-screen recording has no region to sit inside: the middle
            # of the monitor being filmed.
            if overlay is None:
                return
            bounds = overlay.placement.bounds()
            if not self._has_numeral():
                self._numeral = _numeral_over(overlay)
            self._numeral.set_seconds(self._remaining)
            self._numeral.show_centered_on(bounds)
            return
        # Without the overlay the numeral is a window, which only goes where
        # it is put on a platform that places windows.
        if overlay is None and not platform.current.places_windows():
            return
        if not self._has_numeral():
            self._numeral = _numeral_over(overlay)
        self._numeral.set_seconds(self._remaining)
        self._centre_on(rect)

    def _has_numeral(self) -> bool:
        # It goes with its overlay, which can be destroyed first.
        return self._numeral is not None and shiboken6.isValid(self._numeral)

    def _centre_on(self, rect: QRectF) -> None:
        overlay = self._numeral.parentWidget()
        if overlay is not None:
            rect = QRectF(overlay.to_local_point(rect.topLeft()), rect.size())
        self._numeral.show_centered_on(rect)


def _numeral_over(overlay) -> CountdownNumeral:
    numeral = CountdownNumeral(overlay)
    paint_with_entis(numeral)
    return numeral
