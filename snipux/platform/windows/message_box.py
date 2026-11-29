"""A plain message box, for a process with no tray icon and no Qt."""

from __future__ import annotations

import ctypes

# winuser.h. In front, because nothing of this process's is on screen for it
# to belong to.
_MB_ICONWARNING = 0x00000030
_MB_SETFOREGROUND = 0x00010000
_MB_TOPMOST = 0x00040000


def show(text: str) -> None:
    """Show `text` until it is dismissed. Best-effort: the caller has logged
    it."""
    try:
        ctypes.windll.user32.MessageBoxW(
            None, text, "Snipux", _MB_ICONWARNING | _MB_SETFOREGROUND | _MB_TOPMOST
        )
    except (AttributeError, OSError):
        pass
