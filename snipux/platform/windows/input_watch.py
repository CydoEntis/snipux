"""The mouse and keys on Windows, asked for rather than hooked: a hook slows
every click in every program by however long its owner takes to answer."""

from __future__ import annotations

import ctypes

from ..base.inputwatch import (
    LETTERS,
    Button,
    Clicked,
    InputWatch,
    KeyStates,
    Pressed,
    telling,
)

_BUTTONS = {0x01: Button.LEFT, 0x02: Button.RIGHT, 0x04: Button.MIDDLE}
_SM_SWAPBUTTON = 23
_SWAPPED = {Button.LEFT: Button.RIGHT, Button.RIGHT: Button.LEFT}
_MODIFIERS = {"Ctrl": (0x11,), "Alt": (0x12,), "Shift": (0x10,), "Super": (0x5B, 0x5C)}
_RIGHT_ALT = 0xA5
_KEYS = {
    "Enter": 0x0D, "Esc": 0x1B, "Tab": 0x09, "Delete": 0x2E, "Home": 0x24, "End": 0x23,
    "Page Up": 0x21, "Page Down": 0x22, "Left": 0x25, "Up": 0x26, "Right": 0x27,
    "Down": 0x28, **{f"F{number}": 0x6F + number for number in range(1, 13)},
    **{letter: ord(letter) for letter in LETTERS},
}
# Of what GetAsyncKeyState answers: down now, and gone down since last asked.
_DOWN, _SINCE = 0x8000, 0x0001


class WindowsInputWatch(InputWatch):
    def __init__(self):
        self._user32 = ctypes.windll.user32
        self._swapped = bool(self._user32.GetSystemMetrics(_SM_SWAPBUTTON))
        self._buttons = KeyStates()
        self._keys = KeyStates()
        # What was down before any of it was wanted is not news.
        self.poll()

    def poll(self) -> list[Clicked | Pressed]:
        clicked = self._buttons.newly({code for code in _BUTTONS if self._is_down(code)})
        held = {
            name for name, codes in _MODIFIERS.items()
            if any(self._is_down(code) for code in codes)
        }
        pressed = self._keys.newly({name for name, code in _KEYS.items() if self._is_down(code)})
        return [
            *[Clicked(self._meant(_BUTTONS[code])) for code in sorted(clicked)],
            *telling(pressed, held, alt_gr=self._is_down(_RIGHT_ALT)),
        ]

    def _is_down(self, code: int) -> bool:
        """Or was, however briefly, since last asked."""
        return bool(self._user32.GetAsyncKeyState(code) & (_DOWN | _SINCE))

    def _meant(self, button: Button) -> Button:
        """It answers for the buttons themselves, whichever way round they
        are set up to be."""
        return _SWAPPED.get(button, button) if self._swapped else button
