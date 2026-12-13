"""A wheel or touchpad moving the line under it as it turns, and the card it
comes to rest on once it stops."""

from __future__ import annotations

import math

from PySide6.QtCore import QObject, QPoint, QTimer, Signal
from PySide6.QtGui import QWheelEvent

_NOTCH = 120            # one click of a wheel, in eighths of a degree
# Of the way from one card to the next. Two clicks are a card, and one is
# enough to go on to the next once it settles (see `_LEAN`).
_NOTCH_SHARE = 0.5
# A touchpad sends nothing to say it has stopped, so a pause this long does.
_IDLE_MS = 160
# Past either end it gives this much of what is asked, and no more than this
# much of the way to a card, before it is let back.
_GIVE = 0.35
_BAND_SHARE = 0.12
# How far past a card, of the way to the next, it must have gone to carry on
# to that one rather than fall back.
_LEAN = 0.25


class Wheeling(QObject):
    """Logical pixels along the line: 0 has the first card at the left, and
    more goes on to later cards."""

    settled = Signal(int)       # the card to rest with at the left

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        # Where the line is headed, while it is being turned.
        self.aim: float | None = None
        self._way = 0
        self._step = 1
        self._idle = QTimer(self)
        self._idle.setSingleShot(True)
        self._idle.setInterval(_IDLE_MS)
        self._idle.timeout.connect(self._on_idle)

    def turn(self, event: QWheelEvent, at: float, step: int, end: float) -> float:
        """Where the line is headed now: `at` is where it is, `step` from one
        card to the next and `end` as far as it goes."""
        by = _along(event, step)
        self.aim = _resisted(at if self.aim is None else self.aim, by, end, step)
        self._way = (by > 0) - (by < 0) or self._way
        self._step = step
        self._idle.start()
        return self.aim

    def stop(self) -> None:
        self._idle.stop()
        self.aim = None

    def _on_idle(self) -> None:
        card = settled_card(self.aim or 0.0, self._step, self._way)
        self.stop()
        self.settled.emit(card)


def settled_card(aim: float, step: int, way: int) -> int:
    """The card nearest `aim`, leaning the way it was going."""
    along = aim / step
    if way > 0:
        return math.ceil(along - _LEAN)
    if way < 0:
        return math.floor(along + _LEAN)
    return round(along)


def _along(event: QWheelEvent, step: int) -> float:
    """A touchpad says how many pixels it moved, a wheel only how far it
    turned. Turned up or left is back towards the first card."""
    pixels = event.pixelDelta()
    if not pixels.isNull():
        return -_larger(pixels)
    return -_larger(event.angleDelta()) / _NOTCH * step * _NOTCH_SHARE


def _larger(delta: QPoint) -> int:
    """Up and down or across, whichever it mostly is: a finger swiped across
    a touchpad still wobbles up and down a little."""
    return delta.y() if abs(delta.y()) >= abs(delta.x()) else delta.x()


def _resisted(start: float, by: float, end: float, step: int) -> float:
    if (start < 0 and by < 0) or (start > end and by > 0):
        by *= _GIVE
    band = step * _BAND_SHARE
    return max(-band, min(end + band, start + by))
