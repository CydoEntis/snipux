""""Match the monitor": a frame rate chosen as the monitor's own.

Stored as `MATCH_MONITOR` and turned into a number just before a recording
starts, for the monitor it records, so every recorder is still handed a
plain frame rate.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF
from PySide6.QtGui import QGuiApplication

MATCH_MONITOR = 0
# What a monitor whose refresh rate Qt does not know is taken to have.
_UNKNOWN_REFRESH = 60
_FASTEST = 240


def frame_rate_for(chosen: int, rect_logical: QRectF | None) -> int:
    """`chosen`, or for `MATCH_MONITOR` the refresh rate of the screen
    `rect_logical` (absolute logical coordinates) is on -- the primary one
    where it is None or on none -- rounded: 59.94 Hz records 60."""
    if chosen != MATCH_MONITOR:
        return chosen
    screen = None
    if rect_logical is not None:
        screen = QGuiApplication.screenAt(rect_logical.center().toPoint())
    if screen is None:
        screen = QGuiApplication.primaryScreen()
    return monitor_rate(None if screen is None else screen.refreshRate())


def monitor_rate(refresh_hz: float | None) -> int:
    if not refresh_hz or refresh_hz < 1:
        return _UNKNOWN_REFRESH
    return min(_FASTEST, round(refresh_hz))
