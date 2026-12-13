"""What is set on one window's handle: no opening animation, no capture."""

from __future__ import annotations

import ctypes

from snipux import log

# SetWindowDisplayAffinity (winuser.h, Windows 10 2004+): remove the window
# from screen captures entirely while leaving it visible on screen. NOT
# WDA_MONITOR (0x1), the older constant sitting one bit away -- that blanks
# the window to *black* in the capture instead of removing it, which is worse
# than leaving it visible.
_WDA_NONE = 0x00000000

_WDA_EXCLUDEFROMCAPTURE = 0x00000011

# SetWindowPos: back in front of the other topmost windows, where it is,
# at its size, and without being activated -- the game keeps the keyboard.
_HWND_TOPMOST = -1
_SWP_KEEP_ON_TOP = 0x0001 | 0x0002 | 0x0010 | 0x0200  # NOSIZE|NOMOVE|NOACTIVATE|NOOWNERZORDER

# dwmapi.h's DWMWINDOWATTRIBUTE value for "never animate this window".
_DWMWA_TRANSITIONS_FORCEDISABLED = 3


def skip_map_animation(widget) -> bool:
    """Turn off DWM's open/close transition for the overlay, so it can
    show at once instead of mapping transparent and waiting out
    `OverlayWindow._REVEAL_DELAY_MS` -- a wait that existed for GNOME's
    zoom-in and cost every Windows snip 220ms for nothing.

    `winId()` creates the native window here, which is safe: the
    overlay sets its window flags just before asking, and nothing after
    that re-creates it. False -- and the old reveal delay -- if DWM
    refuses, rather than claiming a skip that did not happen.
    """
    try:
        hwnd = int(widget.winId())
    except (RuntimeError, TypeError, ValueError) as exc:
        log.note(f"Note: could not read the window handle to skip its animation: {exc}")
        return False
    disabled = ctypes.c_int(1)
    result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
        ctypes.c_void_p(hwnd),
        _DWMWA_TRANSITIONS_FORCEDISABLED,
        ctypes.byref(disabled),
        ctypes.sizeof(disabled),
    )
    return result == 0


def exclude_from_capture(widget) -> bool:
    """`SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)` -- the
    one platform that can genuinely keep its own chrome out of a
    recording rather than dodging around it.

    `winId()` realises the native window, so this can be asked before
    the widget is shown -- the recording bar asks first, since the answer
    decides where it may go. An affinity set on a native window that is
    later recreated is lost with it, so it is asked again after showing.

    Failure is a returned zero, not an exception -- an unsupported
    build, or a window the compositor will not accept it for -- so the
    result is returned rather than assumed. `False` here is not an
    error the caller has to handle: placement still keeps the bar clear
    of the recorded area on its own, exactly as it must on Linux.
    """
    hwnd = _handle(widget)
    if not hwnd:
        return False
    # `c_void_p` for the HWND, the same way the capture backends hand window
    # handles to user32: an HWND is pointer-sized, and ctypes' default
    # `c_int` conversion would truncate one on 64-bit Windows.
    return bool(
        ctypes.windll.user32.SetWindowDisplayAffinity(
            ctypes.c_void_p(hwnd), ctypes.c_uint(_WDA_EXCLUDEFROMCAPTURE)
        )
    )


def keep_on_top(widget) -> bool:
    """`SetWindowPos(HWND_TOPMOST)` without activating: Qt's `raise_()`
    activates, which would take the keyboard from the game being
    recorded."""
    hwnd = _handle(widget)
    if not hwnd:
        return False
    return bool(
        ctypes.windll.user32.SetWindowPos(
            ctypes.c_void_p(hwnd), ctypes.c_void_p(_HWND_TOPMOST),
            0, 0, 0, 0, ctypes.c_uint(_SWP_KEEP_ON_TOP),
        )
    )


def _handle(widget) -> int:
    """`widget`'s HWND, or 0 where it has none: destroyed, say. Nothing to
    mark then, and nothing on screen to get into a recording."""
    try:
        return int(widget.winId())
    except (AttributeError, TypeError, RuntimeError):
        return 0
