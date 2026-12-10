"""Which rows the style popup shows for a tool, and what their values mean.

Its own table rather than `tokens.STYLE_SECTIONS`, which is what Settings and
the editor's popover offer.
"""

from __future__ import annotations

from dataclasses import fields

from snipux.design import tokens
from snipux.rail import style
from snipux.shapes import Callout

# What the thickness slider and a label's size slider offer, in logical pixels.
WIDTH_RANGE = (1, 20)
TEXT_SLIDER_RANGE = (12, 64)
# Light, Medium and Strong, as `ToolStyle.strength` values.
STRENGTHS = (4, tokens.Metric.BLUR_DEFAULT, 16)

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
    """Empty for a tool with nothing to style: the style dot dims for it."""
    return _ROWS.get(tool, ())


def is_preset(colour: str) -> bool:
    return colour.lower() in {value for value, _name in style.INK_COLOURS}


def nearest_strength(strength: int) -> int:
    return min(STRENGTHS, key=lambda each: abs(each - strength))
