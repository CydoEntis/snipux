"""The Settings window's colours and measurements, in logical pixels.

Constants here are fixed. The accent is the user's to change, so it is asked
for each time (`accent()`), never copied into a module-level name.
"""

from __future__ import annotations

from PySide6.QtGui import QColor

from ...design import tokens

BG_WINDOW = "#181B1F"
BG_SIDEBAR = "#14161A"
BG_GROUP = "#1F2227"
BG_GROUP_HOVER = "#24282D"
BG_GROUP_SELECTED = "#262A30"
BG_INPUT = "#111316"
BG_CONTROL = "#21252A"
BG_CONTROL_HOVER = "#2A2F36"
BG_CHIP = "#23272D"
BG_SEGMENT_ON = "#2C3138"
BG_NAV_ON = "#24282E"
BG_NAV_HOVER = "#1E2227"
LINE_ROW = "#2A2E34"
LINE_CONTROL = "#31363E"
LINE_SIDEBAR = "#23272C"
LINE_SOFT = "#2B2F36"
TEXT = "#E8EAED"
TEXT_2 = "#9CA2AB"
TEXT_NAV = "#A9AFB7"
TEXT_STRONG = "#F2F4F6"
WARN = "#F5A65B"
BADGE_BG = "#2A2620"
BADGE_TEXT = "#F5C27A"
TOGGLE_OFF = "#3A3F47"

DISABLED_OPACITY = 0.45

CARD_RADIUS = 10
CONTROL_RADIUS = 8
SEGMENT_RADIUS = 6
ROW_PAD_H = 18
ROW_PAD_V = 14
ROW_MIN_H = 64
ROW_GAP = 20
ROW_TEXT_MIN_W = 240
CONTROL_H = 36
FIELD_H = 38
SIDEBAR_W = 220
COLUMN_W = 720
COLUMN_PAD = 36


def accent() -> str:
    """The accent as it is now, `#rrggbb`."""
    return tokens.Color.ACCENT


def accent_ink() -> str:
    """Text on the accent, dark or light as the accent needs."""
    return tokens.Color.ACCENT_FG


def faded(colour: str, opacity: float = DISABLED_OPACITY) -> str:
    """`colour` as a stylesheet rgba(), for what is disabled."""
    parts = QColor(colour)
    return f"rgba({parts.red()}, {parts.green()}, {parts.blue()}, {opacity:.2f})"
