"""Which of its style a tool can change on the overlay, and the ranges.

Its own table rather than `tokens.STYLE_SECTIONS`, which is what Settings and
the recording editor's popover offer. The keys and the options panel
(`options.options_for`) both go by it.
"""

from __future__ import annotations

from dataclasses import fields

from snipux.rail import style
from snipux.shapes import Callout

# What the thickness slider and a label's size slider offer, in logical pixels.
WIDTH_RANGE = (1, 20)
TEXT_SLIDER_RANGE = (12, 64)

# A callout offers a fill only where its mark has one to take.
_CALLOUT_FILL = ("fill",) if "fill" in {each.name for each in fields(Callout)} else ()

_ROWS = {
    "select": ("colour", "width"),
    "pen": ("colour", "width"),
    "highlighter": ("colour", "width", "snap"),
    "arrow": ("colour", "width", "dash"),
    "line": ("colour", "width", "dash"),
    "step": ("colour", "width"),
    "rect": ("colour", "width", "fill", "dash"),
    "ellipse": ("colour", "width", "fill", "dash"),
    "callout": ("colour", "width", *_CALLOUT_FILL),
    "text": ("colour", "font", "textsize"),
    "blur": ("strength",),
    "pixelate": ("strength",),
    "spotlight": ("strength",),
    "stamp": ("colour",),
}


def rows_for(tool: str | None) -> tuple[str, ...]:
    """Empty for a tool with nothing to style."""
    return _ROWS.get(tool, ())


def is_preset(colour: str) -> bool:
    return colour.lower() in {value for value, _name in style.INK_COLOURS}
