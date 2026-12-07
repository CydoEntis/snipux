"""The count between pressing Record and recording."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QRectF, QTimer

from snipux import platform
from snipux.flowbars import CountdownNumeral


class Countdown:
    """The seconds left, and the numeral showing them *inside* the region.

    Inside is where the user is already looking: they are watching the thing
    about to be filmed, not the chrome beside it.
    """

    def __init__(self, on_second: Callable[[int], None], on_done: Callable[[], None]):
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

    def stop(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            self._timer = None
        self._remaining = 0

    def take_down(self) -> None:
        self.stop()
        if self._numeral is not None:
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
        if self._numeral is not None:
            self._numeral.set_seconds(self._remaining)

    def _show_numeral(self, rect: QRectF | None) -> None:
        # A full-screen recording has no region to sit inside that is not
        # also the whole screen, and a numeral centred on the desktop would
        # be filmed. The bar's own count carries it in that case -- and
        # where a window cannot be placed at all, since the numeral is one.
        if rect is None or not platform.current.places_windows():
            return
        if self._numeral is None:
            self._numeral = CountdownNumeral()
        self._numeral.set_seconds(self._remaining)
        self._numeral.show_centered_on(rect)
