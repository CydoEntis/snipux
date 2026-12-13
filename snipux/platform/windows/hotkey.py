"""The global hotkeys (SNX-91): registering them, and hearing them.

GNOME owns the key on Linux and invokes `snipux --snip` itself once
`bind_gnome_shortcut()` tells it to -- there is no such service on Windows.
An application registers its own hotkey with Win32's `RegisterHotKey` and
receives `WM_HOTKEY` in its own message loop instead, which means *this*
process must hold the registration for as long as it runs (and Windows
releases it the moment the process doesn't, clean exit or not -- see
`WindowsPlatform.unbind_shortcut`). `HotkeyEventFilter` below is the other
half: the `QAbstractNativeEventFilter` `app` installs on the
`QApplication` to actually notice a registered hotkey firing, since
`RegisterHotKey(None, ...)` posts to this thread's message queue rather than
to any window of ours.

`ctypes` against `user32`, not a new dependency -- see CLAUDE.md on why a
fourth runtime dependency is a decision to raise rather than a detail.
"""

from __future__ import annotations

import ctypes
import sys
from functools import partial
from typing import Callable, Iterable

from PySide6.QtCore import QAbstractNativeEventFilter

from snipux import setup_desktop
from snipux.i18n import tr

from .accelerators import accelerator_to_win32

_WM_HOTKEY = 0x0312

_ERROR_HOTKEY_ALREADY_REGISTERED = 1409

# One fixed id per shortcut snipux holds -- RegisterHotKey's id only has to
# be unique within this process, not system-wide. WM_HOTKEY carries the id
# back in wParam, which is how they are told apart when one fires.
SNIP_HOTKEY_ID = 1

# find_conflict()'s own id, distinct from the two beside it: the
# probe registers and immediately releases a *candidate* combination to see
# whether Windows refuses it, and must never touch the real, held
# registrations bind() already owns while doing so.
_CONFLICT_PROBE_ID = 2

RECORD_HOTKEY_ID = 3

HISTORY_HOTKEY_ID = 4

TEXT_HOTKEY_ID = 5

MEASURE_HOTKEY_ID = 6

STEPS_HOTKEY_ID = 7

DRAW_HOTKEY_ID = 8

REPLAY_HOTKEY_ID = 9

# The Windows Snipping Tool's own global shortcut (Windows 10 1809+) --
# already spoken for on every fresh install, whether or not anything else
# has claimed a hotkey yet, and invisible to a RegisterHotKey probe since it
# is a shell feature, not a process to collide with. In canonical form
# (_MODIFIER_ORDER puts Shift before Super), not the "Win+Shift+S" spelling
# Microsoft's own docs use.
_SNIPPING_TOOL_SHORTCUT = "Shift+Super+S"


class GlobalHotkey:
    """One of the combinations this process holds, if it holds it."""

    def __init__(self, hotkey_id: int, *, noun: str, does: str):
        """`noun` is what messages call it, and `does` what pressing it does,
        both in the user's language."""
        self._id = hotkey_id
        self._noun = noun
        self._does = does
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
            return tr(
                "Could not bind the {shortcut}: {problem}", shortcut=self._noun, problem=problem
            )

        translated = accelerator_to_win32(shortcut)
        if translated is None:
            return tr(
                "'{keys}' is not a key combination Snipux can register on Windows.",
                keys=setup_desktop.human_shortcut(shortcut),
            )

        # Released first, always -- so rebinding to a new combination swaps
        # which one is held rather than leaving the previous registration
        # also grabbed, the same "splice, don't duplicate" care
        # bind_gnome_shortcut()/append_slot() already take on Linux.
        self.release()

        if not ctypes.windll.user32.RegisterHotKey(None, self._id, *translated):
            return self._refusal(shortcut, ctypes.GetLastError())

        self.registered = shortcut
        return setup_desktop.Bound(tr(
            "Bound {keys} to {job}.", keys=setup_desktop.human_shortcut(shortcut), job=self._does
        ))

    def _refusal(self, shortcut: str, error: int) -> str:
        """What to say when `RegisterHotKey` would not take `shortcut`."""
        if error == _ERROR_HOTKEY_ALREADY_REGISTERED:
            return tr(
                "{keys} is already in use by "
                "another application -- Snipux cannot use it to {job}.",
                keys=setup_desktop.human_shortcut(shortcut), job=self._does,
            )
        return tr(
            "Could not bind {keys} (Windows error {error}).",
            keys=setup_desktop.human_shortcut(shortcut), error=error,
        )

    def release(self) -> str:
        """Release this combination, if this process currently holds it."""
        if self.registered is None:
            return tr("No Snipux {shortcut} is currently registered.", shortcut=self._noun)

        shortcut = self.registered
        self.registered = None
        if not ctypes.windll.user32.UnregisterHotKey(None, self._id):
            return tr("Could not release {keys}.", keys=setup_desktop.human_shortcut(shortcut))
        return tr("Released {keys}.", keys=setup_desktop.human_shortcut(shortcut))


def find_conflict(shortcut: str, held: Iterable[str | None]) -> str | None:
    """None if `shortcut` looks free to register, else a short name of
    whatever already holds it.

    Two things can hold a combination here. The Windows Snipping Tool's
    own Win+Shift+S, and Print Screen where Windows is set to open it with
    that, are invisible to any RegisterHotKey probe -- it is a
    shell feature, not a process registration -- so it is named by a
    direct comparison first. Everything else is only visible by
    actually trying to register it, since Win32 has no query for "who
    holds this" the way GNOME's introspectable schemas are: the probe
    registers `shortcut` under a throwaway id distinct from the real ones
    and releases it immediately, so it never actually
    holds the key -- a pure check, not a bind.

    What snipux itself already holds (`held`) is never reported: the probe
    would find our own live registration and call it another application's.
    Whether the two clash with each other is Settings' question, asked
    before this one.
    """
    normalised = setup_desktop.normalise_shortcut(shortcut)
    if normalised is None:
        return None
    if normalised == _SNIPPING_TOOL_SHORTCUT:
        return tr("the Windows Snipping Tool")
    if normalised == "Print" and print_screen_opens_snipping_tool():
        return tr(
            "the Windows Snipping Tool (turn that off in Windows Settings, under "
            "Accessibility, Keyboard)"
        )
    if any(setup_desktop.same_shortcut(shortcut, ours) for ours in held):
        return None

    translated = accelerator_to_win32(shortcut)
    if translated is None:
        return None
    if ctypes.windll.user32.RegisterHotKey(None, _CONFLICT_PROBE_ID, *translated):
        ctypes.windll.user32.UnregisterHotKey(None, _CONFLICT_PROBE_ID)
        return None
    if ctypes.GetLastError() == _ERROR_HOTKEY_ALREADY_REGISTERED:
        return tr("another application")
    return None


def print_screen_opens_snipping_tool() -> bool:
    """Whether Windows' "use the Print screen key to open screen capture" is
    switched on. Only an explicit yes counts: a refusal on a guess would keep
    Print Screen from somebody whose Windows leaves it free."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Keyboard") as key:
            value, _kind = winreg.QueryValueEx(key, "PrintScreenKeyForSnippingEnabled")
    except (ImportError, OSError):
        return False
    return value == 1


_TOOL_OF_ID = {
    TEXT_HOTKEY_ID: setup_desktop.TEXT.name,
    MEASURE_HOTKEY_ID: setup_desktop.MEASURE.name,
    STEPS_HOTKEY_ID: setup_desktop.STEPS.name,
    DRAW_HOTKEY_ID: setup_desktop.DRAW.name,
    REPLAY_HOTKEY_ID: setup_desktop.REPLAY.name,
}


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
    pressed, and calls `on_triggered` when it does (SNX-91) -- or
    `on_record_triggered` or `on_history_triggered`, when the combination is
    the record shortcut's or the recents'.

    `RegisterHotKey(None, ...)` -- a null window handle -- posts
    `WM_HOTKEY` to the *calling thread's* message queue rather than to any
    window, which is exactly what lets it fire while another application
    has focus: there is no window of ours involved, global or not. Qt's own
    Windows event dispatcher already pumps that queue -- it has to, to run
    the event loop at all -- and hands every message it sees to an
    installed `QAbstractNativeEventFilter` before its own handling, which is
    the only hook this process has into that queue; there is no Qt signal
    for "a native message arrived".

    A plain callback rather than a Qt signal: `app` constructs this
    before the object whose method it wants called (`AppController.
    start_capture`) has anywhere else to `connect()` it from.
    """

    def __init__(
        self,
        on_triggered: Callable[[], None],
        on_record_triggered: Callable[[], None] | None = None,
        on_history_triggered: Callable[[], None] | None = None,
        on_tool_triggered: Callable[[str], None] | None = None,
    ):
        super().__init__()
        self._on_triggered = on_triggered
        self._on_optional = {
            RECORD_HOTKEY_ID: on_record_triggered,
            HISTORY_HOTKEY_ID: on_history_triggered,
        }
        if on_tool_triggered is not None:
            for hotkey_id, tool in _TOOL_OF_ID.items():
                self._on_optional[hotkey_id] = partial(on_tool_triggered, tool)

    @staticmethod
    def is_available() -> bool:
        return sys.platform == "win32"

    def nativeEventFilter(self, eventType, message):
        if bytes(eventType) != b"windows_generic_MSG":
            return False, 0
        msg = ctypes.cast(int(message), ctypes.POINTER(_MSG)).contents
        if msg.message == _WM_HOTKEY:
            # Only the optional shortcuts' own ids are singled out, so
            # anything else stays what it always was: a snip.
            triggered = self._on_optional.get(msg.wParam) or self._on_triggered
            triggered()
        # Never consumes the message (False): WM_HOTKEY has no other
        # handler in this process, but deciding that is not this filter's
        # job -- Qt (and whatever else might also be filtering) still gets
        # to see it.
        return False, 0
