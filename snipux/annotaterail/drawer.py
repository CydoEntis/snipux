"""What the drawer under the rail shows for each tool: a family's tools,
then how the next mark is drawn. No widgets: `tooldrawer` draws it.

The keys of what it says are what the overlay's picks act on
(`overlay.drawerpicks`): a `ToolStyle` field, or "tool", "marker",
"picker", "sensitive", "act" and "erase_all".
"""

from __future__ import annotations

from dataclasses import dataclass

from snipux.design import tokens
from snipux.i18n import tr
from snipux.marks import OPACITY_RANGE, STEP_SIZE_RANGE, TEXT_SIZE_RANGE, ToolStyle
from snipux.shapes import PEN_KINDS
from snipux.tooldrawer.model import (
    Button, Choice, Colour, Note, Segments, Slider, Stepper, Toggles, Width,
)

from .drawerparts import actions, dashes, ends, family, fonts, markers, pens
from .rows import HIGHLIGHT_RANGE, WIDTH_RANGE
from .tools import FAMILY_ORDER

_TEXT_STEP = 2


@dataclass(frozen=True)
class Context:
    """What the drawer shows besides a style. `mark_tool` is the tool of
    the mark Move has selected, if there is one."""

    recent: tuple[str, ...] = ()
    hide_sensitive: bool = False
    sensitive_unavailable: str = ""
    has_marks: bool = False
    mark_tool: str | None = None


def groups_for(tool: str | None, style: ToolStyle, context: Context = Context()) -> tuple:
    """The drawer's groups for `tool`, or none: no drawer."""
    if tool == tokens.SELECT_TOOL:
        return _move(style, context)
    if tool == "eraser":
        return _eraser(context)
    for build in (_shape, _pen, _highlighter, _marker, _text, _redact):
        made = build(tool, style, context)
        if made:
            return made
    return ()


def _colour(style: ToolStyle, context: Context) -> Colour:
    return Colour(style.colour, context.recent)


def _width(style: ToolStyle) -> Width:
    return Width("size", tr("Width"), *WIDTH_RANGE, style.size, style.colour)


def _shape(tool, style: ToolStyle, context: Context) -> tuple:
    if tool not in FAMILY_ORDER["shapes"]:
        return ()
    made = (
        family("tool", FAMILY_ORDER["shapes"], tool),
        _colour(style, context), _width(style), dashes(style.dash),
    )
    return made + ends(tool, style)


def _pen(tool, style: ToolStyle, context: Context) -> tuple:
    if tool != "pen":
        return ()
    return (
        pens(PEN_KINDS, style.pen), _colour(style, context), _width(style),
        Slider("opacity", tr("Opacity"), *OPACITY_RANGE, style.opacity, "%"),
    )


def _highlighter(tool, style: ToolStyle, context: Context) -> tuple:
    if tool != "highlighter":
        return ()
    # Set in the highlighter's own units, read out in the pixels it paints.
    shown = round(style.size * tokens.Metric.HIGHLIGHT_MULT)
    snap = tuple(Choice(value, label, text=label) for value, label in tokens.SNAP_CYCLE)
    return (
        _colour(style, context),
        Width("size", tr("Width"), *HIGHLIGHT_RANGE, style.size, style.colour, shown),
        Segments("snap", snap, style.snap, 88),
    )


def _marker(tool, style: ToolStyle, context: Context) -> tuple:
    if tool not in FAMILY_ORDER["markers"]:
        return ()
    made = (markers(tool, style.stamp), _colour(style, context))
    if tool != "step":
        return made
    return made + (
        Width("step_size", tr("Size"), *STEP_SIZE_RANGE, style.step_size, style.colour),
        Stepper(
            "step_start", tr("Start at"), style.step_start, 1, 999,
            Choice("less", tr("Start lower"), text="−"),
            Choice("more", tr("Start higher"), text="+"),
        ),
    )


def _text(tool, style: ToolStyle, context: Context) -> tuple:
    if tool != "text":
        return ()
    return (
        _colour(style, context),
        Segments("font", fonts(), style.font, 32),
        Stepper(
            "text_size", "", style.text_size, *TEXT_SIZE_RANGE,
            Choice("less", tr("Smaller text"), text="A−"),
            Choice("more", tr("Bigger text"), text="A+"), step=_TEXT_STEP,
        ),
        Toggles(
            (Choice("bold", tr("Bold"), text="B", bold=True),
             Choice("box", tr("Dark label behind the text"), text=tr("Label"))),
            tuple(name for name, on in (("bold", style.bold), ("box", style.box)) if on),
        ),
    )


def _redact(tool, style: ToolStyle, context: Context) -> tuple:
    if tool not in FAMILY_ORDER["redact"]:
        return ()
    if tool == "blackout":
        setting = Note(tr("Solid bar, nothing to recover"))
    elif tool == "spotlight":
        setting = Slider("dim", tr("Dim"), 10, 90, style.dim, "%")
    else:
        setting = Slider("strength", tr("Strength"), *tokens.STRENGTH_RANGE, style.strength)
    sensitive = Button(
        "sensitive",
        Choice("sensitive", context.sensitive_unavailable or tr("Hide sensitive info"), "hide",
               tr("Hide sensitive"), enabled=not context.sensitive_unavailable),
        context.hide_sensitive, tr("Sensitive hidden"),
    )
    return family("tool", FAMILY_ORDER["redact"], tool), setting, sensitive


def _move(style: ToolStyle, context: Context) -> tuple:
    if context.mark_tool is None:
        return (Note(tr("Click a mark to change it")),)
    made: tuple = (actions(),)
    rows = _ROWS_OF_MARK.get(context.mark_tool, ())
    if "colour" in rows:
        made += (_colour(style, context),)
    if "width" in rows:
        made += (_width(style),)
    return made


# What of a selected mark's style the Move drawer offers beside its actions.
_ROWS_OF_MARK = {
    **{tool: ("colour", "width") for tool in ("pen", "highlighter", *FAMILY_ORDER["shapes"])},
    "step": ("colour",),
    "stamp": ("colour",),
    "text": ("colour",),
}


def _eraser(context: Context) -> tuple:
    erase_all = Choice("erase_all", tr("Erase all"), "trash", tr("Erase all"),
                       enabled=context.has_marks)
    return Note(tr("Click a mark to erase it")), Button("erase_all", erase_all)
