"""The letters that arm a tool on the overlay.

The shared `tokens.SHORTCUTS` and the overlay's own three. They are not added
there: the recording editor reads that table, and X is its cut key.
"""

from __future__ import annotations

from PySide6.QtCore import Qt

from snipux.design import tokens

_LETTERS = {
    **tokens.SHORTCUTS,
    "N": "step",
    "X": "pixelate",
    tokens.SELECT_KEY: tokens.SELECT_TOOL,
}
TOOL_KEY_CODES = {getattr(Qt.Key, f"Key_{letter}"): tool for letter, tool in _LETTERS.items()}
# Arms the blur family's shown tool, and pressed again the next one.
BLUR_KEY_CODE = getattr(Qt.Key, f"Key_{tokens.REDACTION_KEY}")

# What a tooltip names beside each tool.
TOOL_KEYS = {
    **{tool: letter for letter, tool in tokens.SHORTCUTS.items()},
    "step": "N",
    "blur": tokens.REDACTION_KEY,
    "pixelate": "X",
    tokens.SELECT_TOOL: tokens.SELECT_KEY,
}

# Every tool's letter, in the order the rail's buttons run, for the `?` hints.
RAIL_KEYS = [
    TOOL_KEYS[tool]
    for tool in (
        tokens.SELECT_TOOL, "pen", "highlighter", *tokens.FAMILIES["shapes"], "step",
        "stamp", "text", "blur", "pixelate", "eraser",
    )
] + ["I"]
