"""The annotation data model and the flattening renderer.

Annotations are kept as data -- never painted directly and destructively onto
a live canvas pixmap -- and `render()` flattens an ordered list of them onto a
*copy* of the base image. This buys exact undo, non-destructive editing, and
correct blur/pixelate, and it is what lets the same list back both a live
preview and the final saved image.

A `Shape` is coordinate-space agnostic -- just a bag of `QPointF`s a
`QPainter` draws -- but each of its callers commits to one space and never
mixes them within itself: the review window and the player store
**image-pixel** coordinates. `OverlayWindow` (overlay) stores
**overlay-window** coordinates instead -- local to that widget's own top-left,
the same space its `_selection` already lives in -- per
docs/design/overlay-redesign.md's "Ink lives in screen coordinates": marks
never move when the selection is re-framed, only the clip rect drawn over them
does. `render_selection()` is what bridges that second convention back to
image-pixel space, once, at export -- points and painted lengths alike, see
`Shape._scaled`.

The marks are in one file per family (`strokes`, `lines`, `boxes`,
`obscuring`, `spotlight`, `text`, `callout`, `steps`, `stamps`, `closeup`), over
what they share (`base`, `style`, `pixels`); `renderer` flattens them, `transform` moves one
into another space, and `finalize` decides what a drag commits.
"""

from .base import Shape
from .boxes import Crop, Ellipse, Rectangle
from .callout import Callout
from .closeup import CloseUp
from .finalize import finalize_mark
from .lines import Arrow, Line
from .obscuring import Blackout, Blur, ObscuringShape, Pixelate, Redact
from .renderer import render, render_selection
from .spotlight import Spotlight
from .stamps import Stamp
from .steps import StepMarker, next_step_number
from .strokes import PEN_KINDS, Highlighter, Pen
from .text import Text
from .transform import transformed
from .watermark import Watermark

__all__ = [
    "Arrow",
    "Blackout",
    "Blur",
    "Callout",
    "CloseUp",
    "Crop",
    "Ellipse",
    "Highlighter",
    "PEN_KINDS",
    "Line",
    "ObscuringShape",
    "Pen",
    "Pixelate",
    "Rectangle",
    "Redact",
    "Shape",
    "Spotlight",
    "Stamp",
    "StepMarker",
    "Text",
    "Watermark",
    "finalize_mark",
    "next_step_number",
    "render",
    "render_selection",
    "transformed",
]
