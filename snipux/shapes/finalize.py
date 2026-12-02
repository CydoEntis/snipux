"""What a finished drag commits, if anything."""

from __future__ import annotations

from dataclasses import replace

from .base import Shape, rect_from_corners
from .boxes import Crop, Ellipse, Rectangle
from .callout import Callout
from .closeup import CloseUp
from .lines import Arrow, Line
from .obscuring import ObscuringShape
from .strokes import Highlighter, Pen


# Below this bounding-box size (in either axis) a drag is treated as a
# stray click rather than a deliberate mark -- docs/design/overlay-redesign.md's
# "Drawing": "shapes need > 3px in either axis". Not named in tokens.py: it
# governs commit-vs-discard at release time, not anything painted.
DROP_THRESHOLD = 3.0


# Dragged corner to corner, so a box too small in both axes was a stray click.
# An *or* over the axes, not an *and*: a horizontal or vertical drag is a
# deliberate mark even though it is exactly zero in the other axis.
_TWO_POINT = (Arrow, Rectangle, Ellipse, Line, Crop, ObscuringShape, Callout, CloseUp)


def finalize_mark(shape: Shape) -> Shape | None:
    """The release-time gate between an in-progress drag and the ink layer.

    Returns the shape to commit, or `None` if it should be discarded
    instead -- per docs/design/overlay-redesign.md's "Marks under the
    minimum size are discarded on release", which is what stops a stray
    click from leaving an invisible dot in the undo stack. A freehand mark
    needs more than one point, since a plain click never reaches a second
    `mouseMoveEvent` to append one; a two-point mark needs its bounding box
    to exceed `DROP_THRESHOLD`.

    `Rectangle` alone is also normalised to top-left/bottom-right order:
    `draw()` tolerates either order for the live preview, but the
    *committed* shape needs a stable convention for later callers (eraser
    hit-testing, `transformed`). The rest keep their corners as dragged.
    For `Callout` that matters: its `start` *is* the tail's own tip, and
    normalising it away would silently move what the mark is pointing at.

    Every other shape (`Text`, `StepMarker`) has no drag size or corner
    order, so it is returned unchanged.
    """
    if isinstance(shape, (Pen, Highlighter)):
        return shape if len(shape.points) > 1 else None
    if not isinstance(shape, _TWO_POINT):
        return shape
    rect = rect_from_corners(shape.start, shape.end)
    if rect.width() <= DROP_THRESHOLD and rect.height() <= DROP_THRESHOLD:
        return None
    if isinstance(shape, Rectangle):
        return replace(shape, start=rect.topLeft(), end=rect.bottomRight())
    return shape
