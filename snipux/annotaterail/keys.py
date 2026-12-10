"""The letters that arm a tool on the overlay.

The shared `tokens.SHORTCUTS` with the overlay's own changes. They are not
made there: the editor and the recording editor read that table, where X is
the cut key and E the eraser. Here X is the eraser, E opens Edit and C the
colour, so the callout moves to Shift C.
"""

from __future__ import annotations

from PySide6.QtCore import Qt

from snipux.design import tokens

EDIT_KEY = "E"
COLOUR_KEY = "C"
_TAKEN = {EDIT_KEY, COLOUR_KEY}

_LETTERS = {
    **{key: tool for key, tool in tokens.SHORTCUTS.items() if key not in _TAKEN},
    "N": "step",
    "X": "eraser",
    tokens.SELECT_KEY: tokens.SELECT_TOOL,
}
TOOL_KEY_CODES = {getattr(Qt.Key, f"Key_{letter}"): tool for letter, tool in _LETTERS.items()}
SHIFT_KEY_CODES = {Qt.Key.Key_C: "callout"}
# Arms the blur family's shown tool, and pressed again the next one.
BLUR_KEY_CODE = getattr(Qt.Key, f"Key_{tokens.REDACTION_KEY}")

# What a tooltip names beside each tool.
TOOL_KEYS = {
    **{tool: letter for letter, tool in tokens.SHORTCUTS.items() if letter not in _TAKEN},
    "step": "N",
    "eraser": "X",
    "callout": "Shift C",
    "blur": tokens.REDACTION_KEY,
    tokens.SELECT_TOOL: tokens.SELECT_KEY,
}

# Every tool's letter, in the order the rail's buttons run, for the `?` hints.
RAIL_KEYS = [
    TOOL_KEYS[tool]
    for tool in (
        tokens.SELECT_TOOL, "pen", "highlighter", "rect", "ellipse", "arrow", "line",
        "step", "stamp", "text", "blur", "eraser",
    )
] + ["I", COLOUR_KEY, EDIT_KEY]
