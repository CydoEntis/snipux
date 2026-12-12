"""What the options panel shows for a tool on the overlay: its `rows_for`, as
the panel the image editor has too (`popovers.options`) lays them out."""

from __future__ import annotations

from snipux.design import tokens
from snipux.i18n import tr
from snipux.marks import ToolStyle
from snipux.popovers.options import Palette, PopupState, Size
from snipux.rail import style

from .rows import TEXT_SLIDER_RANGE, WIDTH_RANGE, rows_for

PALETTE = Palette(tuple(style.INK_COLOURS))
_THICKNESS = Size("stroke", tr("Thickness"), *WIDTH_RANGE, tokens.Metric.STROKE_DEFAULT)
# A highlighter paints its stroke widened.
_WIDTH = Size(
    "highlight", tr("Width"), *WIDTH_RANGE, tokens.Metric.STROKE_DEFAULT,
    drawn=tokens.Metric.HIGHLIGHT_MULT,
)
_TEXT_SIZE = Size("text", tr("Text size"), *TEXT_SLIDER_RANGE, TEXT_SLIDER_RANGE[0])
_STRENGTH = Size("strength", tr("Strength"), *tokens.STRENGTH_RANGE, tokens.Metric.BLUR_DEFAULT)
# Blur and pixelate are one row's two ways; blackout has nothing to set.
_OBSCURE = ("blur", "pixelate")


def options_for(
    tool: str | None, tool_style: ToolStyle, recent: list[str], *, of_mark: bool = False
) -> PopupState:
    """Empty for Move and for a tool with nothing to style: no panel.
    `of_mark` is a drawn mark's style, which cannot become another tool."""
    rows = rows_for(tool)
    if tool == tokens.SELECT_TOOL or not rows:
        return PopupState()
    return PopupState(
        tool=tool,
        fill=tool_style.fill if "fill" in rows else None,
        dash=tool_style.dash if "dash" in rows else None,
        font=tool_style.font if "font" in rows else None,
        colour=tool_style.colour if "colour" in rows else None,
        recent=tuple(recent),
        **_mode(tool, rows, tool_style, of_mark),
        **_slider(tool, rows, tool_style),
    )


def _mode(tool: str, rows: tuple[str, ...], tool_style: ToolStyle, of_mark: bool) -> dict:
    if tool in _OBSCURE and not of_mark:
        return {"mode": "obscure", "mode_value": tool}
    if "snap" in rows:
        return {"mode": "snap", "mode_value": tool_style.snap}
    if "font" in rows:
        return {"mode": "text", "mode_value": "label" if tool_style.box else "plain"}
    return {}


def _slider(tool: str, rows: tuple[str, ...], tool_style: ToolStyle) -> dict:
    if "width" in rows:
        size = _WIDTH if tool == "highlighter" else _THICKNESS
        return {"size": size, "value": tool_style.size}
    if "textsize" in rows:
        return {"size": _TEXT_SIZE, "value": tool_style.text_size}
    if "strength" in rows:
        return {"size": _STRENGTH, "value": tool_style.strength}
    return {}
