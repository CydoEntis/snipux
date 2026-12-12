"""The pop-up's slider value, as a tool's style or a drawn mark holds it."""

from __future__ import annotations

from dataclasses import replace

from ... import shapes
from ...design import tokens
from ...marks import ToolStyle
from ...popovers.options import Size


def of_style(size: Size, style: ToolStyle) -> int:
    kind = size.kind
    if kind == "highlight":
        return round(style.size * tokens.Metric.HIGHLIGHT_MULT)
    if kind == "step":
        return style.step_size
    if kind == "text":
        return style.text_size
    if kind in ("strength", "dim"):
        return getattr(style, kind)
    return round(style.size)


def style_fields(size: Size, value: int) -> dict:
    """What to change in a `ToolStyle` for the slider to read `value`."""
    if size.kind == "highlight":
        # A highlighter paints its stroke widened.
        return {"size": value / tokens.Metric.HIGHLIGHT_MULT}
    name = {"step": "step_size", "text": "text_size", "stroke": "size"}
    return {name.get(size.kind, size.kind): value}


def of_mark(size: Size, mark: shapes.Shape) -> int:
    kind = size.kind
    if kind == "highlight":
        return round(mark.stroke_width * tokens.Metric.HIGHLIGHT_MULT)
    if kind == "step":
        return round(mark.diameter)
    if kind == "text":
        return mark.font_size()
    if kind == "strength":
        return mark.strength
    if kind == "dim":
        return round(mark._alpha() * 100)
    return round(mark.stroke_width)


def resized(size: Size, mark: shapes.Shape, value: int) -> shapes.Shape:
    kind = size.kind
    if kind == "highlight":
        return replace(mark, stroke_width=value / tokens.Metric.HIGHLIGHT_MULT)
    field = {
        "step": "diameter", "text": "text_size", "strength": "strength",
        "stroke": "stroke_width", "dim": "dim",
    }[kind]
    return replace(mark, **{field: value / 100 if kind == "dim" else value})
