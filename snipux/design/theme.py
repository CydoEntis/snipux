"""The accent colour, as the user wants it.

Every accent in `tokens` is the green of the icon's marquee or its softer form,
named again wherever something uses it. Those names are what changes here; what
is drawn on a picture is never one of them.
"""

from __future__ import annotations

import inspect

from PySide6.QtGui import QColor

from . import tokens

# What small text needs to be read on the windows' own ground.
_READABLE = 4.5
_SOFT = 0.4             # of the way to white
_DARK_INK, _LIGHT_INK = tokens.Color.ACCENT_FG, "#ffffff"

_DEFAULT = tokens.Color.ACCENT
_DEFAULT_SOFT = tokens.Color.ACCENT_SOFT


def _named(value: str, names_end: str = "") -> list[tuple[type, str]]:
    return [
        (owner, name)
        for _owner_name, owner in inspect.getmembers(tokens, inspect.isclass)
        for name, own in vars(owner).items()
        if own == value and name.endswith(names_end)
    ]


_ACCENTS = _named(_DEFAULT)
_SOFTS = _named(_DEFAULT_SOFT)
_INKS = _named(_DARK_INK, "ACCENT_FG")


def apply(accent: str | None) -> None:
    """`accent` as `#rrggbb`, or None for Snipux's own. What is already on
    screen keeps the one it was built with."""
    colour = QColor(accent or "")
    if not colour.isValid() or colour.name() == _DEFAULT:
        _set(_DEFAULT, _DEFAULT_SOFT, _DARK_INK)
        return
    colour = readable(colour)
    ink = max(
        (QColor(_DARK_INK), QColor(_LIGHT_INK)), key=lambda it: contrast(it, colour)
    )
    _set(colour.name(), _towards_white(colour, _SOFT).name(), ink.name())


def _set(accent: str, soft: str, ink: str) -> None:
    for names, value in ((_ACCENTS, accent), (_SOFTS, soft), (_INKS, ink)):
        for owner, name in names:
            setattr(owner, name, value)


def readable(colour: QColor) -> QColor:
    """`colour`, as much lighter as it takes to be read on the windows."""
    ground = QColor(tokens.Win.WINDOW_BG)
    for step in range(21):
        lighter = _towards_white(colour, step / 20)
        if contrast(lighter, ground) >= _READABLE:
            return lighter
    return QColor(_LIGHT_INK)


def contrast(one: QColor, other: QColor) -> float:
    """WCAG's."""
    low, high = sorted((_luminance(one), _luminance(other)))
    return (high + 0.05) / (low + 0.05)


def _luminance(colour: QColor) -> float:
    def linear(part: float) -> float:
        return part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4

    red, green, blue = (linear(part) for part in colour.getRgbF()[:3])
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _towards_white(colour: QColor, share: float) -> QColor:
    return QColor.fromRgbF(*(part + (1 - part) * share for part in colour.getRgbF()[:3]))
