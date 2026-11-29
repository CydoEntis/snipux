"""A shortcut as Win32 spells it: modifier flags and a virtual key."""

from __future__ import annotations

from snipux import setup_desktop

# Win32 RegisterHotKey modifier flags (winuser.h) -- ctypes has no symbolic
# version of these built in, same as the structs the capture backends
# define by hand for the same reason.
_MOD_ALT = 0x0001

_MOD_CONTROL = 0x0002

_MOD_SHIFT = 0x0004

_MOD_WIN = 0x0008

# Vista+: one WM_HOTKEY per press, not one per OS key-repeat tick while held.
_MOD_NOREPEAT = 0x4000

# setup_desktop.normalise_shortcut() only ever emits these four canonical
# modifier names (see its own _MODIFIER_ORDER) -- a KeyError here would mean
# that contract broke, not that a user typed something unexpected.
_MODIFIER_FLAGS = {
    "Control": _MOD_CONTROL,
    "Alt": _MOD_ALT,
    "Shift": _MOD_SHIFT,
    "Super": _MOD_WIN,
}

# Named keys `setup_desktop.normalise_shortcut()` can hand back that don't
# reduce to a single character -- not exhaustive (see `accelerator_to_win32`),
# just the ones the design's own conflict tables and recorder already name.
_VK_NAMES = {
    "Print": 0x2C,  # VK_SNAPSHOT
    "Insert": 0x2D,
    "Delete": 0x2E,
    "Home": 0x24,
    "End": 0x23,
    "PgUp": 0x21,
    "PgDown": 0x22,
    "Up": 0x26,
    "Down": 0x28,
    "Left": 0x25,
    "Right": 0x27,
    "Tab": 0x09,
    "Space": 0x20,
    "Escape": 0x1B,
    "Backspace": 0x08,
    "Return": 0x0D,
    "Enter": 0x0D,
}


def accelerator_to_win32(shortcut: str) -> tuple[int, int] | None:
    """The canonical `Control+Alt+S` -> `(MOD_CONTROL | MOD_ALT |
    MOD_NOREPEAT, VK_S)`, the pair `RegisterHotKey` wants -- or `None` if
    `shortcut` names a key this module doesn't know how to translate.

    A single letter or digit needs no lookup table at all: Win32's
    VK_A..VK_Z and VK_0..VK_9 constants are numerically identical to
    `ord("A")`..`ord("Z")`/`ord("0")`..`ord("9")`, which is also why
    `setup_desktop.normalise_shortcut()` already uppercases a
    single-character key on the way in. Anything else -- a function key, or
    one of the handful of named keys in `_VK_NAMES` -- is looked up rather
    than guessed, so an unrecognised key is reported as unsupported instead
    of silently registering the wrong one.
    """
    normalised = setup_desktop.normalise_shortcut(shortcut)
    if normalised is None:
        return None

    *modifier_names, key = normalised.split("+")
    modifiers = _MOD_NOREPEAT
    for name in modifier_names:
        modifiers |= _MODIFIER_FLAGS[name]

    if len(key) == 1 and key.isalnum():
        return modifiers, ord(key.upper())
    if key in _VK_NAMES:
        return modifiers, _VK_NAMES[key]
    if key[:1] == "F" and key[1:].isdigit():
        n = int(key[1:])
        if 1 <= n <= 24:
            return modifiers, 0x70 + (n - 1)  # VK_F1..VK_F24
    return None
