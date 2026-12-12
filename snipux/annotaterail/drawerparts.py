"""The drawer's rows of glyphs: a family's tools, a pen's kinds, the line and
the ends of a shape, a label's faces and what can be done to a mark."""

from __future__ import annotations

from dataclasses import fields

from snipux.design import tokens
from snipux.i18n import tr
from snipux.marks import ToolStyle
from snipux.shapes import Callout
from snipux.tooldrawer.model import Choice, Icons

from .keys import TOOL_KEYS
from .tools import QUICK_STAMPS, name_of

# The glyph each tool has in the drawer, where it is not the rail's.
_GLYPHS = {"pixelate": "pixelate", "blackout": "blackout", "spotlight": "spotlight"}
_PEN_NAMES = {"pen": tr("Pen"), "pencil": tr("Pencil"), "marker": tr("Marker")}
_STAMP_NAMES = {"check": tr("Check"), "cross": tr("Cross"), "star": tr("Star")}
# A line's look as its glyph is drawn, in the SVG's own units.
_DASH_GLYPHS = {"solid": "", "dashed": "4 3", "dotted": "0.01 3.6"}
ALL_STAMPS = "stamps"
_CALLOUT_FILLS = "fill" in {each.name for each in fields(Callout)}


def family(key: str, tools: tuple[str, ...], current: str) -> Icons:
    return Icons(key, tuple(
        Choice(tool, name_of(tool), _GLYPHS.get(tool, tool), key=TOOL_KEYS.get(tool, ""),
               fill=1.0 if tool == "blackout" else 0.0)
        for tool in tools
    ), current)


def pens(kinds: tuple[str, ...], current: str) -> Icons:
    return Icons("pen", tuple(Choice(kind, _PEN_NAMES[kind], kind) for kind in kinds), current)


def markers(tool: str, stamp: str) -> Icons:
    """Numbers, the three stamps used most, and the way to every stamp."""
    choices = [Choice("step", name_of("step"), "step", key=TOOL_KEYS["step"])]
    choices += [Choice(kind, _STAMP_NAMES[kind], kind) for kind in QUICK_STAMPS]
    choices.append(Choice(ALL_STAMPS, tr("All stamps"), "stamps", key=TOOL_KEYS["stamp"]))
    if tool == "step":
        current = "step"
    else:
        current = stamp if stamp in QUICK_STAMPS else ALL_STAMPS
    return Icons("marker", tuple(choices), current)


def dashes(current: str) -> Icons:
    return Icons("dash", tuple(
        Choice(name, tr("{style} line", style=label), "dash", dash=_DASH_GLYPHS[name] or "")
        for name, _pattern, label in tokens.DASH_CYCLE
    ), current)


def ends(tool: str, style: ToolStyle) -> tuple:
    """A closed shape's fill, an arrow's heads; a line has neither."""
    if tool == "arrow":
        return (Icons("both_heads", (
            Choice("one", tr("One arrowhead"), "headOne"),
            Choice("both", tr("Arrowheads at both ends"), "headBoth"),
        ), "both" if style.both_heads else "one"),)
    if tool == "line" or (tool == "callout" and not _CALLOUT_FILLS):
        return ()
    return (Icons("fill", (
        Choice("outline", tr("Outline"), "fillBox"),
        Choice("filled", tr("Filled"), "fillBox", fill=0.55),
    ), style.fill),)


def fonts() -> tuple[Choice, ...]:
    names = {"sans": tr("Sans"), "serif": tr("Serif"), "mono": tr("Mono"),
             "hand": tr("Handwritten")}
    return tuple(Choice(face, name, text="Aa", font=face) for face, name in names.items())


def actions() -> Icons:
    """What Move can do to the mark it has selected."""
    return Icons("act", (
        Choice("duplicate", tr("Duplicate"), "duplicate"),
        Choice("front", tr("Bring to front"), "toFront"),
        Choice("back", tr("Send to back"), "toBack"),
        Choice("delete", tr("Delete"), "trash", key="Del"),
    ))
