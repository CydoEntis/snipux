"""The global capture hotkey (SNX-91): registering it, and hearing it.

GNOME owns the key on Linux and invokes `snipux --snip` itself once
`bind_gnome_shortcut()` tells it to -- there is no such service on Windows.
An application registers its own hotkey with Win32's `RegisterHotKey` and
receives `WM_HOTKEY` in its own message loop instead, which means *this*
process must hold the registration for as long as it runs (and Windows
releases it the moment the process doesn't, clean exit or not -- see
`WindowsPlatform.unbind_shortcut`). `HotkeyEventFilter` below is the other
half: the `QAbstractNativeEventFilter` `app.py` installs on the
`QApplication` to actually notice a registered hotkey firing, since
`RegisterHotKey(None, ...)` posts to this thread's message queue rather than
to any window of ours.

`ctypes` against `user32`, not a new dependency -- see CLAUDE.md on why a
fourth runtime dependency is a decision to raise rather than a detail.
"""

from __future__ import annotations

import ctypes
import sys
from typing import Callable

from PyQt6.QtCore import QAbstractNativeEventFilter

from snipux import setup_desktop

from .accelerators import accelerator_to_win32

_WM_HOTKEY = 0x0312

_ERROR_HOTKEY_ALREADY_REGISTERED = 1409

# snipux only ever holds one hotkey registration at a time, so a single,
# fixed id is enough -- RegisterHotKey's id only has to be unique within
# this process, not system-wide.
_HOTKEY_ID = 1

# conflict()'s own id, distinct from _HOTKEY_ID above: the
# probe registers and immediately releases a *candidate* combination to see
# whether Windows refuses it, and must never touch the real, held
# registration bind() already owns under _HOTKEY_ID while doing so.
_CONFLICT_PROBE_ID = 2

# The Windows Snipping Tool's own global shortcut (Windows 10 1809+) --
# already spoken for on every fresh install, whether or not anything else
# has claimed a hotkey yet, and invisible to a RegisterHotKey probe since it
# is a shell feature, not a process to collide with. In canonical form
# (_MODIFIER_ORDER puts Shift before Super), not the "Win+Shift+S" spelling
# Microsoft's own docs use.
_SNIPPING_TOOL_SHORTCUT = "Shift+Super+S"


def _refusal(shortcut: str, error: int) -> str:
    """What to say when `RegisterHotKey` would not take `shortcut`."""
    if error == _ERROR_HOTKEY_ALREADY_REGISTERED:
        return (
            f"{setup_desktop.human_shortcut(shortcut)} is already in use by "
            "another application -- Snipux cannot use it too."
        )
    return (
        f"Could not bind {setup_desktop.human_shortcut(shortcut)} "
        f"(Windows error {error})."
    )


class GlobalHotkey:
    """The one combination this process holds, if any."""

    def __init__(self):
        # None means "nothing currently registered" -- the state
        # bind()/release() both read and update, so a rebind (Settings'
        # Save button) knows to release the old combination first rather
        # than leaving it also held.
        self.registered: str | None = None

    def bind(self, shortcut: str) -> str:
        """Register `shortcut`, in place of whatever is registered now, and
        say how that went -- see `WindowsPlatform.bind_shortcut`."""
        problem = setup_desktop.validate_shortcut(shortcut)
        if problem is not None:
            return f"Could not bind the shortcut: {problem}"

        translated = accelerator_to_win32(shortcut)
        if translated is None:
            return (
                f"'{setup_desktop.human_shortcut(shortcut)}' is not a key "
                "combination Snipux can register on Windows."
            )

        # Released first, always -- so rebinding to a new combination swaps
        # which one is held rather than leaving the previous registration
        # also grabbed, the same "splice, don't duplicate" care
        # bind_gnome_shortcut()/_append_slot() already take on Linux.
        self.release()

        if not ctypes.windll.user32.RegisterHotKey(None, _HOTKEY_ID, *translated):
            return _refusal(shortcut, ctypes.GetLastError())

        self.registered = shortcut
        return f"Bound {setup_desktop.human_shortcut(shortcut)} to start a snip."

    def release(self) -> str:
        """Release whatever this process currently holds, if anything."""
        if self.registered is None:
            return "No Snipux shortcut is currently registered."

        shortcut = self.registered
        self.registered = None
        if not ctypes.windll.user32.UnregisterHotKey(None, _HOTKEY_ID):
            return f"Could not release {setup_desktop.human_shortcut(shortcut)}."
        return f"Released {setup_desktop.human_shortcut(shortcut)}."

    def conflict(self, shortcut: str) -> str | None:
        """None if `shortcut` looks free to register, else a short name of
        whatever already holds it.

        Two things can hold a combination here. The Windows Snipping Tool's
        own Win+Shift+S is invisible to any RegisterHotKey probe -- it is a
        shell feature, not a process registration -- so it is named by a
        direct comparison first. Everything else is only visible by
        actually trying to register it, since Win32 has no query for "who
        holds this" the way GNOME's introspectable schemas are: the probe
        registers `shortcut` under a throwaway id distinct from the real
        `_HOTKEY_ID` and releases it immediately, so it never actually
        holds the key -- a pure check, not a bind.

        The shortcut snipux itself already holds is never reported as a
        conflict with itself; without that check the probe above would
        find its own live registration and misreport it as a clash.
        """
        normalised = setup_desktop.normalise_shortcut(shortcut)
        if normalised is None:
            return None
        if normalised == _SNIPPING_TOOL_SHORTCUT:
            return "the Windows Snipping Tool"
        if (
            self.registered is not None
            and setup_desktop.normalise_shortcut(self.registered) == normalised
        ):
            return None

        translated = accelerator_to_win32(shortcut)
        if translated is None:
            return None
        if ctypes.windll.user32.RegisterHotKey(None, _CONFLICT_PROBE_ID, *translated):
            ctypes.windll.user32.UnregisterHotKey(None, _CONFLICT_PROBE_ID)
            return None
        if ctypes.GetLastError() == _ERROR_HOTKEY_ALREADY_REGISTERED:
            return "another application"
        return None


class _MSG(ctypes.Structure):
    """The Win32 `MSG` struct (winuser.h), trimmed to the fields
    `HotkeyEventFilter` actually reads -- ctypes has no symbolic version of
    this one either, same as the capture structs.
    """

    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("message", ctypes.c_uint),
        ("wParam", ctypes.c_size_t),
        ("lParam", ctypes.c_ssize_t),
        ("time", ctypes.c_uint32),
        ("pt_x", ctypes.c_long),
        ("pt_y", ctypes.c_long),
    ]


class HotkeyEventFilter(QAbstractNativeEventFilter):
    """Watches every native Windows message Qt's event loop pumps for the
    one thing this process actually cares about: the `WM_HOTKEY` that fires
    when the combination `WindowsPlatform.bind_shortcut()` registered is
    pressed, and calls `on_triggered` when it does (SNX-91).

    `RegisterHotKey(None, ...)` -- a null window handle -- posts
    `WM_HOTKEY` to the *calling thread's* message queue rather than to any
    window, which is exactly what lets it fire while another application
    has focus: there is no window of ours involved, global or not. Qt's own
    Windows event dispatcher already pumps that queue -- it has to, to run
    the event loop at all -- and hands every message it sees to an
    installed `QAbstractNativeEventFilter` before its own handling, which is
    the only hook this process has into that queue; there is no Qt signal
    for "a native message arrived".

    A plain callback rather than a Qt signal: `app.py` constructs this
    before the object whose method it wants called (`AppController.
    start_capture`) has anywhere else to `connect()` it from.
    """

    def __init__(self, on_triggered: Callable[[], None]):
        super().__init__()
        self._on_triggered = on_triggered

    @staticmethod
    def is_available() -> bool:
        return sys.platform == "win32"

    def nativeEventFilter(self, eventType, message):
        if bytes(eventType) != b"windows_generic_MSG":
            return False, 0
        msg = ctypes.cast(int(message), ctypes.POINTER(_MSG)).contents
        if msg.message == _WM_HOTKEY:
            self._on_triggered()
        # Never consumes the message (False): WM_HOTKEY has no other
        # handler in this process, but deciding that is not this filter's
        # job -- Qt (and whatever else might also be filtering) still gets
        # to see it.
        return False, 0
