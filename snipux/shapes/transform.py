"""A mark moved into another coordinate space."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QRectF

from .base import Shape


def transformed(shape: Shape, map_point, length_scale: float = 1.0) -> Shape:
    """Return a copy of `shape` with every point passed through `map_point`
    (a `QPointF -> QPointF` callable), and every length it paints with
    stretched by `length_scale`, the factor `map_point` stretches distances
    by (see `Shape._scaled`). `shape` itself is left untouched.

    Dispatches on field name rather than shape type: every shape class ink
    can be made of stores its geometry under one of exactly three names —
    `points` (Pen/Highlighter), `start`/`end` (Line/Arrow/Rectangle/Ellipse/
    ObscuringShape/Crop) or `point` (Text/StepMarker) — so a future shape
    class needs no matching update here as long as it reuses one of those
    names, which every existing one already does. Lengths need no such
    convention: `length_scale` lives on `Shape` itself. A snapped
    highlighter's `bands` are the one geometry beside `points`, and move
    corner by corner with them.
    """
    shape = replace(shape, length_scale=shape.length_scale * length_scale)
    if hasattr(shape, "points"):
        moved = replace(shape, points=[map_point(point) for point in shape.points])
        if getattr(moved, "bands", None):
            moved = replace(moved, bands=[
                QRectF(map_point(band.topLeft()), map_point(band.bottomRight()))
                for band in moved.bands
            ])
        return moved
    if hasattr(shape, "start") and hasattr(shape, "end"):
        return replace(shape, start=map_point(shape.start), end=map_point(shape.end))
    if hasattr(shape, "point"):
        return replace(shape, point=map_point(shape.point))
    raise TypeError(f"don't know how to translate a {type(shape).__name__}")
