"""Seeing the mouse clicked and a shortcut pressed in any program.

Only while something the user started needs it, and only these: a key is told
of when Ctrl, Alt or the Windows key is held with it, or when it is one that
types nothing. What anyone types, a password among it, is never seen.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto


class Button(Enum):
    LEFT = auto()
    MIDDLE = auto()
    RIGHT = auto()


@dataclass(frozen=True)
class Clicked:
    button: Button
    # Logical, virtual-desktop. None where the toolkit can be asked where the
    # pointer is, which a Wayland client cannot.
    at: tuple[int, int] | None = None


@dataclass(frozen=True)
class Pressed:
    keys: str       # "Ctrl+Shift+S"


# Held with another key, in the order they are named in.
MODIFIERS = ("Ctrl", "Alt", "Shift", "Super")
# Keys that type nothing, told of by themselves too.
TYPELESS = (
    "Enter", "Esc", "Tab", "Delete", "Home", "End", "Page Up", "Page Down",
    "Left", "Right", "Up", "Down", *[f"F{number}" for number in range(1, 13)],
)
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def telling(down: set[str], held: set[str], *, alt_gr: bool = False) -> list[Pressed]:
    """What is told of `down`, the keys that have just gone down, with `held`
    of `MODIFIERS`. `alt_gr` is Ctrl and Alt to some systems, and types."""
    if alt_gr:
        held = held - {"Ctrl", "Alt"}
    shortcut = bool(held - {"Shift"})
    named = [name for name in MODIFIERS if name in held]
    return [
        Pressed("+".join([*named, key]))
        for key in sorted(down) if key in TYPELESS or (shortcut and key in LETTERS)
    ]


class InputWatch:
    """Asked many times a second, on the UI thread."""

    def poll(self) -> list[Clicked | Pressed]:
        """What has happened since it was last asked."""
        raise NotImplementedError

    def close(self) -> None:
        pass


class KeyStates:
    """Turns which are down now into which have just gone down."""

    def __init__(self):
        self._down: set = set()

    def newly(self, down: set) -> set:
        new = down - self._down
        self._down = down
        return new
