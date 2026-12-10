"""A key press, spelled as Snipux stores a shortcut."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence

from .... import setup_desktop

# The order is fixed: this exact string is what the clash check and the
# desktop's own bindings are keyed on.
_MODIFIERS = (
    (Qt.KeyboardModifier.ControlModifier, "Control"),
    (Qt.KeyboardModifier.AltModifier, "Alt"),
    (Qt.KeyboardModifier.ShiftModifier, "Shift"),
    (Qt.KeyboardModifier.MetaModifier, "Super"),
)

MODIFIER_KEYS = {
    Qt.Key.Key_Control: "Control",
    Qt.Key.Key_Alt: "Alt",
    Qt.Key.Key_Shift: "Shift",
    Qt.Key.Key_Meta: "Super",
    Qt.Key.Key_Super_L: "Super",
    Qt.Key.Key_Super_R: "Super",
}

# Pressed on the way to a combination, and never part of one.
IGNORED_KEYS = frozenset(
    {
        Qt.Key.Key_AltGr,
        Qt.Key.Key_CapsLock,
        Qt.Key.Key_NumLock,
        Qt.Key.Key_ScrollLock,
    }
)

# Print Screen's key codes. X11 calls it SysReq while Alt is held.
PRINT_KEYS = frozenset({Qt.Key.Key_Print, Qt.Key.Key_SysReq})

# Qt's short names, which neither Windows' key table nor Hyprland knows.
_LONG_NAMES = {
    "Del": "Delete", "Ins": "Insert", "Esc": "Escape", "Backtab": "Tab", "SysReq": "Print",
}


def modifiers_held(modifiers: Qt.KeyboardModifier, pressed: str = "", released: str = "") -> list[str]:
    """The modifiers down, in stored order. An event for a modifier key does
    not say whether that key is among them, hence `pressed` and `released`."""
    held = {name for flag, name in _MODIFIERS if modifiers & flag}
    held.add(pressed)
    held.discard(released)
    return [name for _flag, name in _MODIFIERS if name in held]


def accelerator(key: int, modifiers: list[str]) -> str | None:
    """`Control+Alt+S`, or None for a key that cannot be stored."""
    name = QKeySequence(key).toString()
    name = _LONG_NAMES.get(name, name)
    if len(name) == 1:
        name = name.upper()
    combination = "+".join([*modifiers, name])
    return combination if setup_desktop.validate_shortcut(combination) is None else None
