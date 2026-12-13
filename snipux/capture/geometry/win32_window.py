"""What Win32 says about one top-level window. Rects are physical pixels."""

from __future__ import annotations

import ctypes

from PySide6.QtCore import QRectF

from ..win32_structs import RECT, MonitorInfo

DWMWA_CLOAKED = 14
DWMWA_EXTENDED_FRAME_BOUNDS = 9
MONITOR_DEFAULTTONEAREST = 2
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_LAYERED = 0x00080000
_CLICK_THROUGH = WS_EX_LAYERED | WS_EX_TRANSPARENT

# Win32 class names of the shell's own chrome -- Progman and WorkerW
# host the desktop wallpaper/icons (WorkerW is created alongside
# Progman on modern Windows and can also span the whole virtual
# desktop), Shell_TrayWnd is the primary taskbar and
# Shell_SecondaryTrayWnd is a taskbar on a secondary monitor. None of
# these is something a user ever means by "window".
SHELL_CLASS_NAMES = frozenset(
    {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}
)


def enum_windows(user32, visit) -> None:
    """Call `visit(hwnd)` for every top-level window, topmost first, until
    it answers False."""

    def _visit(hwnd, _lparam) -> bool:
        return visit(hwnd)

    # ctypes.WINFUNCTYPE is only constructed here, where the caller has
    # checked it is on Windows -- it doesn't exist off Windows at all, so
    # referencing it at module scope would break importing this module on
    # Linux, where its tests run.
    enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(_visit)
    user32.EnumWindows(enum_proc, 0)


def is_hidden(user32, dwmapi, hwnd) -> bool:
    """Whether `hwnd` is not on screen: invisible, minimised or cloaked."""
    return bool(
        not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd) or is_cloaked(dwmapi, hwnd)
    )


def process_id(user32, hwnd) -> int:
    pid = ctypes.c_uint32(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def is_cloaked(dwmapi, hwnd) -> bool:
    cloaked = ctypes.c_int(0)
    ok = dwmapi.DwmGetWindowAttribute(
        hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
    )
    return ok == 0 and cloaked.value != 0


def is_shell_window(user32, hwnd) -> bool:
    """True for the shell's own desktop/workspace/taskbar chrome (see
    `SHELL_CLASS_NAMES`) -- these are real, visible, non-minimised,
    non-cloaked top-level windows, so class name is the only thing
    that actually distinguishes them from an application window.
    """
    buffer = ctypes.create_unicode_buffer(256)
    if not user32.GetClassNameW(hwnd, buffer, len(buffer)):
        return False
    return buffer.value in SHELL_CLASS_NAMES


def is_click_through(user32, hwnd) -> bool:
    """Whether clicks pass through `hwnd` to whatever is behind it: the
    overlay a game launcher, chat app or graphics driver lays over a
    full-screen game, say. Windows' own hit-testing looks through these,
    so a click on one is a click on what is under it."""
    return user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & _CLICK_THROUGH == _CLICK_THROUGH


def monitor_rect(user32, hwnd) -> QRectF | None:
    """The rect (absolute logical coordinates, same space as
    `frame_bounds`) of the monitor `hwnd` sits on -- `MONITOR_DEFAULTTONEAREST` so a window straddling two monitors, or one
    whose reported position is briefly off every monitor mid-move,
    still gets an answer instead of none at all. `None` only when
    Windows itself can't answer (no monitors, or a stale handle),
    which `on_its_monitor` treats as "can't tell, so leave the window
    as it is".
    """
    hmonitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    if not hmonitor:
        return None
    info = MonitorInfo()
    info.cbSize = ctypes.sizeof(MonitorInfo)
    if not user32.GetMonitorInfoW(hmonitor, ctypes.byref(info)):
        return None
    monitor = info.rcMonitor
    width = monitor.right - monitor.left
    height = monitor.bottom - monitor.top
    if width <= 0 or height <= 0:
        return None
    return QRectF(monitor.left, monitor.top, width, height)


def on_its_monitor(user32, hwnd, rect: QRectF) -> QRectF | None:
    """`rect`, cut to the monitor `hwnd` sits on where it is larger than
    that monitor; None where nothing of it is on it.

    Cut rather than dropped. A full-screen window can be larger than its
    monitor -- a frame pushed off its edges -- and dropping it made a
    click on it take whatever window lay behind, which could be on, and
    recorded from, another monitor. A window spanning the whole desktop
    still never comes back wider than one monitor: the shell's own are
    refused by class first (`is_shell_window`).
    """
    monitor = monitor_rect(user32, hwnd)
    if monitor is None:
        return rect
    if rect.width() <= monitor.width() and rect.height() <= monitor.height():
        return rect
    clipped = rect.intersected(monitor)
    return None if clipped.isEmpty() else clipped


def frame_bounds(dwmapi, user32, hwnd) -> QRectF | None:
    rect = RECT()
    ok = dwmapi.DwmGetWindowAttribute(
        hwnd,
        DWMWA_EXTENDED_FRAME_BOUNDS,
        ctypes.byref(rect),
        ctypes.sizeof(rect),
    )
    if ok != 0 and not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    width = rect.right - rect.left
    height = rect.bottom - rect.top
    if width <= 0 or height <= 0:
        return None
    return QRectF(rect.left, rect.top, width, height)


def window_title(user32, hwnd) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value
