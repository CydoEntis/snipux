"""The Win32 structures the window and monitor queries fill in -- ctypes has
no symbolic version of any of them built in.
"""

from __future__ import annotations

import ctypes


class RECT(ctypes.Structure):
    """Win32 `RECT`, shared by `GetWindowRect` and
    `DwmGetWindowAttribute(..., DWMWA_EXTENDED_FRAME_BOUNDS, ...)` below --
    ctypes has no symbolic version of this struct built in either, same as
    `win32_blit.BitmapInfoHeader`.
    """

    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class MonitorInfoExW(ctypes.Structure):
    """Win32 `MONITORINFOEXW` -- `GetMonitorInfoW`'s output, for
    `win32_screens.monitor_map`.

    `szDevice` is the trailing `WCHAR[32]` that makes this the EX variant;
    it is not read, but the struct must carry it or `cbSize` describes a
    shorter struct than the name promises and the call fails.
    """

    _fields_ = [
        ("cbSize", ctypes.c_uint32),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", ctypes.c_uint32),
        ("szDevice", ctypes.c_wchar * 32),
    ]


class MonitorInfo(ctypes.Structure):
    """Win32 `MONITORINFO`, just enough of it for `GetMonitorInfoW()` below
    -- ctypes has no symbolic version of this struct either, same as
    `RECT` above. `cbSize` must be set to `sizeof(MonitorInfo)` before
    the call, per the Win32 convention every size-prefixed struct here
    follows.
    """

    _fields_ = [
        ("cbSize", ctypes.c_uint32),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", ctypes.c_uint32),
    ]
