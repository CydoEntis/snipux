"""The keys that style the armed tool.

The handoff is plain that one row with a popover is only better than a visible
tray if the keyboard is behind it: 1-8 pick a swatch, [ and ] step the stroke,
D cycles the line style, and a pick never closes the popover.
"""

from __future__ import annotations

from PySide6.QtCore import Qt

from snipux import design

# The swatch keys, by Qt key code: 1 is the first of `tokens.SETTINGS_SWATCHES`.
SWATCH_KEY_CODES = {
    getattr(Qt.Key, f"Key_{number}"): number - 1
    for number in range(1, len(design.tokens.SETTINGS_SWATCHES) + 1)
}
# [ thinner, ] thicker -- or, for a redaction, weaker and stronger.
STEP_KEY_CODES = {Qt.Key.Key_BracketLeft: -1, Qt.Key.Key_BracketRight: 1}
LINE_STYLE_KEY_CODE = Qt.Key.Key_D
LINE_STYLE_KEY = "D"
STEP_KEYS = "[ ]"
