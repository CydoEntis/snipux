"""From a tool's name and a drag to the mark being drawn."""

from __future__ import annotations

import math
from dataclasses import fields, replace

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QImage

from snipux import shapes, textsnap
from snipux.design import tokens
from snipux.shapes import Shape


# Tool name -> Shape subclass. Kept here rather than in overlay because
# the review window's Annotate mode builds marks from the very same tool
# names -- the design's "one tool set, one mark model, two places it can
# appear". A tool added to one surface is a tool both surfaces get.
FREEHAND_TOOLS = {"pen": shapes.Pen, "highlighter": shapes.Highlighter}

TWO_POINT_TOOLS = {
    "arrow": shapes.Arrow,
    "rect": shapes.Rectangle,
    "ellipse": shapes.Ellipse,
    "line": shapes.Line,
    "callout": shapes.Callout,
}

# The redaction family: one tool per sibling, so which one a drag commits is
# the tool itself rather than a mode read off a tray.
REDACTION_TOOLS = {
    "blur": shapes.Blur,
    "pixelate": shapes.Pixelate,
    "blackout": shapes.Blackout,
    "spotlight": shapes.Spotlight,
}


def begin_stroke(
    tool: str | None,
    point: QPointF,
    *,
    colour,
    stroke_width: int,
    step_number: int = 1,
    blur_strength: int | None = None,
    fill: str = "outline",
    dash: str = "solid",
    stamp: str = tokens.STAMP_DEFAULT,
    pen: str = "pen",
    opacity: int = 100,
    both_heads: bool = False,
    dim: int | None = None,
) -> Shape | None:
    """The shape a press with `tool` starts, or None if that tool has no
    drag gesture (`step` commits on the click; `text` opens an editor; the
    eraser removes rather than adds).

    `point` is in whatever space the caller draws in -- window coordinates
    for the overlay, image coordinates for the review window. The shape
    neither knows nor cares, which is what lets one factory serve both.

    `fill` and `dash` are `FILL_CYCLE`/`DASH_CYCLE` names, and reach only a
    shape that has them: a rectangle or ellipse takes both, a line or arrow
    only `dash`, every other tool neither. The handoff remembers a style per
    tool with both keys in it whether that tool uses them or not, so a
    caller can pass one straight through. Likewise `stamp` reaches only a
    stamp, `pen` and `opacity` (percent) a pen, `both_heads` an arrow and
    `dim` (percent) a spotlight.
    """
    ink = dict(colour=colour, stroke_width=stroke_width)
    if tool in FREEHAND_TOOLS:
        own = dict(kind=pen, opacity=opacity / 100) if tool == "pen" else {}
        return FREEHAND_TOOLS[tool](**ink, points=[point], **own)
    ends = dict(start=point, end=point)
    if tool in TWO_POINT_TOOLS:
        shape_class = TWO_POINT_TOOLS[tool]
        style = _styled_fields(shape_class, fill=fill, dash=dash, both=both_heads)
        return shape_class(**ink, **ends, **style)
    if tool == "stamp":
        return shapes.Stamp(**ink, **ends, kind=stamp)
    if tool in REDACTION_TOOLS:
        return REDACTION_TOOLS[tool](**ink, **ends, **_obscuring(tool, blur_strength, dim))
    return None


def _obscuring(tool: str, strength: int | None, dim: int | None) -> dict:
    """A redaction's own fields: how strong, and a spotlight's dim."""
    extra = {} if strength is None else {"strength": strength}
    if tool == "spotlight" and dim is not None:
        extra["dim"] = dim / 100
    return extra


def _styled_fields(shape_class: type[Shape], **style) -> dict:
    """The fields among `style` that `shape_class` has."""
    taken = {each.name for each in fields(shape_class)}
    return {name: value for name, value in style.items() if name in taken}


def extend_stroke(shape: Shape, point: QPointF, *, constrain: bool = False) -> None:
    """Grow an in-progress `shape` to `point`.

    Freehand strokes append a point; every other shape moves its `end`.
    Both classes share those field names, so this one split covers all of
    them.

    `constrain` is Shift held: a line, an arrow or a freehand stroke runs
    straight at a multiple of 45 degrees from where it began, and anything
    drawn as a box is square.
    """
    if isinstance(shape, (shapes.Pen, shapes.Highlighter)):
        if constrain:
            start = shape.points[0]
            shape.points[:] = [start, _to_45_degrees(start, point)]
        else:
            shape.points.append(point)
    elif not constrain:
        shape.end = point
    elif isinstance(shape, (shapes.Line, shapes.Arrow)):
        shape.end = _to_45_degrees(shape.start, point)
    else:
        shape.end = _square(shape.start, point)


def _to_45_degrees(start: QPointF, point: QPointF) -> QPointF:
    across, down = point.x() - start.x(), point.y() - start.y()
    step = math.pi / 4
    angle = round(math.atan2(down, across) / step) * step
    # The pointer's reach along that direction, so the end stays under it.
    length = across * math.cos(angle) + down * math.sin(angle)
    return QPointF(start.x() + length * math.cos(angle), start.y() + length * math.sin(angle))


def _square(start: QPointF, point: QPointF) -> QPointF:
    across, down = point.x() - start.x(), point.y() - start.y()
    side = max(abs(across), abs(down))
    return QPointF(start.x() + math.copysign(side, across), start.y() + math.copysign(side, down))


def snap_to_text(
    shape: Shape, image: QImage, scale_x: float = 1.0, scale_y: float = 1.0
) -> Shape:
    """`shape` fitted to the lines of text it swept in `image`, when it is a
    highlighter that swept any; otherwise `shape` itself.

    Shared by the overlay and the review window for the reason the tool
    tables above are: one mark model, two places it is drawn.

    Coordinates: `shape` is in its caller's space, and `scale_x`/`scale_y`
    are `image`'s pixels per unit of that space along each axis -- the
    frozen frame's pixels per logical pixel on the overlay, above 1 on a
    scaled display, and exactly 1 in the review window, whose marks are
    already image pixels. `textsnap` works wholly in `image`'s pixels, and
    the bands come back here converted into `shape`'s space.
    """
    if not isinstance(shape, shapes.Highlighter) or image.isNull():
        return shape
    if scale_x <= 0 or scale_y <= 0:
        return shape
    in_pixels = [QPointF(point.x() * scale_x, point.y() * scale_y) for point in shape.points]
    # The width the sweep was painted at, which is how far it reached.
    width = shape.stroke_width * tokens.Metric.HIGHLIGHT_MULT * (scale_x + scale_y) / 2
    bands = textsnap.text_bands(image, in_pixels, width)
    if not bands:
        return shape
    return replace(shape, bands=[
        QRectF(band.x() / scale_x, band.y() / scale_y, band.width() / scale_x, band.height() / scale_y)
        for band in bands
    ])
