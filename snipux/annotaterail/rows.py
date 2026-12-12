"""Which of its style a tool can change on the overlay, and the ranges.

Its own table rather than `tokens.STYLE_SECTIONS`, which is what Settings and
the recording editor's popover offer. The keys go by it, and so does what the
drawer offers for a mark Move has selected.
"""

from __future__ import annotations

from dataclasses import fields

from snipux.rail import style
from snipux.shapes import Callout

# What the width slider offers, in logical pixels; a highlighter's setting,
# which it paints `HIGHLIGHT_MULT` times as wide.
WIDTH_RANGE = (1, 24)
HIGHLIGHT_RANGE = (1, 12)
STEP_SIZE_STEP = 2
DIM_STEP = 5

# A callout offers a fill only where its mark has one to take.
_CALLOUT_FILL = ("fill",) if "fill" in {each.name for each in fields(Callout)} else ()

_ROWS = {
    "select": ("colour", "width"),
    "pen": ("colour", "width"),
    "highlighter": ("colour", "width", "snap"),
    "arrow": ("colour", "width", "dash"),
    "line": ("colour", "width", "dash"),
    "step": ("colour", "stepsize"),
    "rect": ("colour", "width", "fill", "dash"),
    "ellipse": ("colour", "width", "fill", "dash"),
    "callout": ("colour", "width", *_CALLOUT_FILL),
    "text": ("colour", "font", "textsize"),
    "blur": ("strength",),
    "pixelate": ("strength",),
    "spotlight": ("dim",),
    "stamp": ("colour",),
}


def width_range(tool: str | None) -> tuple[int, int]:
    return HIGHLIGHT_RANGE if tool == "highlighter" else WIDTH_RANGE


def rows_for(tool: str | None) -> tuple[str, ...]:
    """Empty for a tool with nothing to style."""
    return _ROWS.get(tool, ())


def is_preset(colour: str) -> bool:
    return colour.lower() in {value for value, _name in style.INK_COLOURS}
