"""What can be done to a mark after it is drawn: its outline, the handles on
it, and copies of it moved, reshaped or restyled.

Functions of a shape, with no widget and no store: a mark is never changed
where it is, for the undo history holds the very objects that were on
screen. Coordinates are whatever space the mark's own points are in, which
in the editor windows is the document's pixels.
"""

from __future__ import annotations

from dataclasses import fields, replace

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor

from . import shapes
from .marks import FREEHAND_TOOLS, REDACTION_TOOLS, TWO_POINT_TOOLS, ToolStyle
from .shapes import Shape

# A handle's name -> how far along the mark's box it is, across and down.
_BOX_HANDLES = {
    "nw": (0.0, 0.0), "n": (0.5, 0.0), "ne": (1.0, 0.0), "e": (1.0, 0.5),
    "se": (1.0, 1.0), "s": (0.5, 1.0), "sw": (0.0, 1.0), "w": (0.0, 0.5),
}
_ENDS = ("start", "end")
_BOXES = (shapes.Rectangle, shapes.Ellipse, shapes.ObscuringShape, shapes.CloseUp, shapes.Stamp)

_CURSORS = {
    "n": Qt.CursorShape.SizeVerCursor, "s": Qt.CursorShape.SizeVerCursor,
    "e": Qt.CursorShape.SizeHorCursor, "w": Qt.CursorShape.SizeHorCursor,
    "nw": Qt.CursorShape.SizeFDiagCursor, "se": Qt.CursorShape.SizeFDiagCursor,
    "ne": Qt.CursorShape.SizeBDiagCursor, "sw": Qt.CursorShape.SizeBDiagCursor,
}

_TOOLS = {
    **{kind: tool for tool, kind in FREEHAND_TOOLS.items()},
    **{kind: tool for tool, kind in TWO_POINT_TOOLS.items()},
    **{kind: tool for tool, kind in REDACTION_TOOLS.items()},
    # Hide sensitive's own black, which has no tool.
    shapes.Redact: "blackout",
    shapes.StepMarker: "step",
    shapes.Stamp: "stamp",
    shapes.Text: "text",
}


def tool_of(shape: Shape) -> str | None:
    """The tool that draws marks like `shape`."""
    return _TOOLS.get(type(shape))


def bounds(shape: Shape) -> QRectF:
    """The box round what `shape` paints."""
    if isinstance(shape, shapes.Text):
        return shape.chip_rect()
    if isinstance(shape, shapes.StepMarker):
        return shape._rect()
    if isinstance(shape, shapes.Callout):
        return shape.outline().boundingRect()
    if isinstance(shape, (shapes.Pen, shapes.Highlighter)):
        if getattr(shape, "bands", None):
            box = QRectF(shape.bands[0])
            for band in shape.bands[1:]:
                box = box.united(band)
            return box
        xs = [point.x() for point in shape.points]
        ys = [point.y() for point in shape.points]
        half = shape._pen().widthF() / 2
        return QRectF(
            QPointF(min(xs), min(ys)), QPointF(max(xs), max(ys))
        ).adjusted(-half, -half, half, half)
    return box_of(shape.start, shape.end)


def box_of(start: QPointF, end: QPointF) -> QRectF:
    return QRectF(start, end).normalized()


def box_handles(box: QRectF) -> dict[str, QPointF]:
    return {
        name: QPointF(box.x() + box.width() * x, box.y() + box.height() * y)
        for name, (x, y) in _BOX_HANDLES.items()
    }


def box_resized(box: QRectF, handle: str, to: QPointF) -> QRectF:
    """`box` with `handle` dragged to `to`, and turned the right way out
    again where that took it past the far side."""
    left, top, right, bottom = box.left(), box.top(), box.right(), box.bottom()
    if "w" in handle:
        left = to.x()
    if "e" in handle:
        right = to.x()
    if "n" in handle:
        top = to.y()
    if "s" in handle:
        bottom = to.y()
    return QRectF(QPointF(left, top), QPointF(right, bottom)).normalized()


def handles(shape: Shape) -> dict[str, QPointF]:
    """The points `shape` can be reshaped by: both ends of a line, the eight
    of a box, and none on a mark that has no size of its own to change."""
    if isinstance(shape, (shapes.Line, shapes.Arrow, shapes.Callout)):
        return {name: QPointF(getattr(shape, name)) for name in _ENDS}
    if isinstance(shape, _BOXES):
        return box_handles(bounds(shape))
    return {}


def cursor(handle: str) -> Qt.CursorShape:
    return _CURSORS.get(handle, Qt.CursorShape.CrossCursor)


def moved(shape: Shape, by: QPointF) -> Shape:
    return shapes.transformed(shape, lambda point: point + by)


def resized(shape: Shape, handle: str, to: QPointF) -> Shape:
    """`shape` with `handle` dragged to `to`."""
    if handle in _ENDS:
        return replace(shape, **{handle: QPointF(to)})
    box = box_resized(bounds(shape), handle, to)
    return replace(shape, start=box.topLeft(), end=box.bottomRight())


def style_of(shape: Shape) -> ToolStyle:
    """What `shape` was drawn with, as its tool's popover shows it."""
    label = (
        dict(font=shape.font, text_size=shape.font_size(), bold=shape.bold, box=shape.box)
        if isinstance(shape, shapes.Text) else {}
    )
    return ToolStyle(
        **label,
        colour=shape.colour.name(),
        size=round(shape.stroke_width),
        dash=getattr(shape, "dash", "solid"),
        fill=getattr(shape, "fill", "outline"),
        strength=getattr(shape, "strength", ToolStyle.strength),
        snap="text" if getattr(shape, "bands", None) else "free",
        stamp=shape.kind if isinstance(shape, shapes.Stamp) else ToolStyle.stamp,
        **_own_fields(shape),
    )


def _own_fields(shape: Shape) -> dict:
    """What of its style only one kind of mark has."""
    if isinstance(shape, shapes.StepMarker):
        return dict(step_size=round(shape.diameter))
    if isinstance(shape, shapes.Arrow):
        return dict(both_heads=shape.both)
    if isinstance(shape, shapes.Spotlight) and shape.dim is not None:
        return dict(dim=round(shape.dim * 100))
    if not isinstance(shape, shapes.Pen):
        return {}
    return dict(pen=shape.kind, opacity=round(shape.opacity * 100))


def styled(shape: Shape, style: ToolStyle) -> Shape:
    """`shape` as drawn with `style`, but for a highlighter's snapping, which
    takes the picture it is on."""
    has = {each.name for each in fields(shape)}
    extra = {
        name: getattr(style, name)
        for name in ("dash", "fill", "strength") if name in has
    }
    if isinstance(shape, shapes.Text):
        extra = _label_fields(shape, style)
    if isinstance(shape, shapes.Pen):
        extra = dict(kind=style.pen, opacity=style.opacity / 100)
    if isinstance(shape, shapes.StepMarker):
        extra = dict(diameter=style.step_size)
    if isinstance(shape, shapes.Arrow):
        extra["both"] = style.both_heads
    if isinstance(shape, shapes.Spotlight) and style.dim != ToolStyle.dim:
        extra["dim"] = style.dim / 100
    return replace(
        shape, colour=QColor(style.colour), stroke_width=style.size, **extra
    )


def _label_fields(label: shapes.Text, style: ToolStyle) -> dict:
    """A label's own fields from `style`. Its type size is whichever of the
    two was changed: the label's own, or the stroke width the editor window's
    size control sets."""
    size = label.text_size
    if style.text_size != label.font_size():
        size = style.text_size
    elif style.size != round(label.stroke_width):
        size = None
    return dict(font=style.font, text_size=size, bold=style.bold, box=style.box)
