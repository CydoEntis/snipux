"""What the taskbar leaves of a monitor, as Windows has it this moment."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QMargins, QRect

from snipux.capture.win32_structs import RECT, MonitorInfo

_MONITOR_DEFAULTTONULL = 0


def taken_by_the_taskbar(screen) -> QMargins | None:
    """Logical pixels along each edge of `screen`, or None where Windows
    cannot say.

    Asked rather than read from `QScreen.availableGeometry()`, which is what
    Qt was last told: a program that has run since before the taskbar was
    there, or through a sleep, can still have the whole screen.
    """
    geometry, scale = screen.geometry(), screen.devicePixelRatio()
    info = _monitor_around(geometry, scale)
    if info is None:
        return None
    return margins_between(info.rcMonitor, info.rcWork, scale)


def margins_between(whole: RECT, work: RECT, scale: float) -> QMargins:
    edges = (
        work.left - whole.left, work.top - whole.top,
        whole.right - work.right, whole.bottom - work.bottom,
    )
    return QMargins(*(max(0, round(edge / scale)) for edge in edges))


def _monitor_around(geometry: QRect, scale: float) -> MonitorInfo | None:
    """Qt keeps a monitor's corner in physical pixels and scales its size."""
    middle = wintypes.POINT(
        geometry.x() + round(geometry.width() * scale / 2),
        geometry.y() + round(geometry.height() * scale / 2),
    )
    try:
        user32 = ctypes.windll.user32
    except AttributeError:
        return None
    # A handle is a pointer, which ctypes would cut to 32 bits.
    user32.MonitorFromPoint.restype = ctypes.c_void_p
    user32.MonitorFromPoint.argtypes = (wintypes.POINT, wintypes.DWORD)
    monitor = user32.MonitorFromPoint(middle, _MONITOR_DEFAULTTONULL)
    if not monitor:
        return None
    info = MonitorInfo()
    info.cbSize = ctypes.sizeof(MonitorInfo)
    if not user32.GetMonitorInfoW(ctypes.c_void_p(monitor), ctypes.byref(info)):
        return None
    return info
