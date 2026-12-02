"""The mouse and keys on X11, asked of the server directly: Qt sees them only
over its own windows. On Wayland no program may."""

from __future__ import annotations

import ctypes
import ctypes.util

from ..base.inputwatch import (
    LETTERS,
    Button,
    Clicked,
    InputWatch,
    KeyStates,
    Pressed,
    telling,
)

_BUTTON_MASKS = {1 << 8: Button.LEFT, 1 << 9: Button.MIDDLE, 1 << 10: Button.RIGHT}
_MODIFIERS = {
    "Ctrl": ("Control_L", "Control_R"), "Alt": ("Alt_L",),
    "Shift": ("Shift_L", "Shift_R"), "Super": ("Super_L", "Super_R"),
}
_NAMES = {
    "Enter": "Return", "Esc": "Escape", "Page Up": "Prior", "Page Down": "Next",
}
_KEYS = {
    **{
        name: _NAMES.get(name, name) for name in (
            "Enter", "Esc", "Tab", "Delete", "Home", "End", "Page Up", "Page Down",
            "Left", "Right", "Up", "Down",
        )
    },
    **{f"F{number}": f"F{number}" for number in range(1, 13)},
    **{letter: letter.lower() for letter in LETTERS},
}


class X11InputWatch(InputWatch):
    """Raises OSError where the server cannot be asked."""

    def __init__(self):
        self._x11 = _load()
        self._display = self._x11.XOpenDisplay(None)
        if not self._display:
            raise OSError("the X server could not be reached")
        self._root = self._x11.XDefaultRootWindow(self._display)
        names = {name: (keysym,) for name, keysym in _KEYS.items()}
        self._codes = {name: self._keycodes(each) for name, each in names.items()}
        self._held_codes = {name: self._keycodes(each) for name, each in _MODIFIERS.items()}
        self._buttons, self._keys = KeyStates(), KeyStates()
        # What was down before any of it was wanted is not news.
        self.poll()

    def _keycodes(self, keysyms: tuple[str, ...]) -> list[int]:
        codes = []
        for name in keysyms:
            keysym = self._x11.XStringToKeysym(name.encode())
            code = self._x11.XKeysymToKeycode(self._display, keysym)
            if code:
                codes.append(code)
        return codes

    def poll(self) -> list[Clicked | Pressed]:
        mask = self._button_mask()
        clicked = self._buttons.newly({each for each in _BUTTON_MASKS if mask & each})
        bits = ctypes.create_string_buffer(32)
        self._x11.XQueryKeymap(self._display, bits)
        pressed = self._keys.newly(_among(bits.raw, self._codes))
        held = _among(bits.raw, self._held_codes)
        return [
            *[Clicked(_BUTTON_MASKS[each]) for each in sorted(clicked)],
            *telling(pressed, held),
        ]

    def _button_mask(self) -> int:
        root, child = ctypes.c_ulong(), ctypes.c_ulong()
        numbers = [ctypes.c_int() for _ in range(4)]
        mask = ctypes.c_uint()
        self._x11.XQueryPointer(
            self._display, self._root, ctypes.byref(root), ctypes.byref(child),
            *[ctypes.byref(number) for number in numbers], ctypes.byref(mask),
        )
        return mask.value

    def close(self) -> None:
        if self._display:
            self._x11.XCloseDisplay(self._display)
            self._display = None


def _among(bits: bytes, codes: dict[str, list[int]]) -> set[str]:
    """Those of `codes` that are down, in the server's 256 bits."""
    return {
        name for name, each in codes.items()
        if any(bits[code // 8] >> code % 8 & 1 for code in each)
    }


def _load():
    library = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
    library.XOpenDisplay.restype = ctypes.c_void_p
    library.XOpenDisplay.argtypes = [ctypes.c_char_p]
    library.XDefaultRootWindow.restype = ctypes.c_ulong
    library.XStringToKeysym.restype = ctypes.c_ulong
    library.XStringToKeysym.argtypes = [ctypes.c_char_p]
    library.XKeysymToKeycode.restype = ctypes.c_ubyte
    library.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    library.XQueryPointer.argtypes = [
        ctypes.c_void_p, ctypes.c_ulong, *[ctypes.c_void_p] * 7
    ]
    library.XQueryKeymap.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    library.XCloseDisplay.argtypes = [ctypes.c_void_p]
    library.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    return library
