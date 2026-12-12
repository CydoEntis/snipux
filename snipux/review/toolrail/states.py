"""The pop-up's rows for a tool, or for a mark that is selected."""

from __future__ import annotations

from ... import markedit, shapes
from ...i18n import tr
from ...popovers.options import Action, PopupState
from . import sizes, spec
from .styles import EditorStyles


def tool_state(tool: str | None, styles: EditorStyles, *, has_marks: bool) -> PopupState:
    if tool is None or tool in (spec.SELECT, spec.EYEDROPPER):
        return PopupState()
    if tool == "eraser":
        clear = Action("clear", tr("Clear all marks"), danger=True, enabled=has_marks)
        return PopupState(tool=tool, actions=(clear,))
    style = styles.of(tool)
    size = spec.SIZES.get(tool)
    mode, mode_value = None, ""
    if tool in spec.HIDES:
        mode, mode_value = "hide", tool
    elif tool == "text":
        mode, mode_value = "text", "label" if style.box else "plain"
    return PopupState(
        tool=tool,
        shapes=spec.SHAPES if tool in spec.SHAPES else (),
        fill=style.fill if tool in ("rect", "ellipse") else None,
        both_heads=style.both_heads if tool == "arrow" else None,
        mode=mode,
        mode_value=mode_value,
        colour=style.colour if tool in spec.COLOURED else None,
        recent=tuple(styles.recent),
        stamp=style.stamp if tool == "stamp" else None,
        size=size,
        value=sizes.of_style(size, style) if size else 0,
    )


def mark_state(mark: shapes.Shape, styles: EditorStyles) -> PopupState:
    tool = markedit.tool_of(mark)
    # Hide sensitive's black has no slider, and neither has Redact's.
    size = spec.SIZES.get(tool)
    return PopupState(
        tool=tool or "",
        colour=mark.colour.name() if tool in spec.COLOURED else None,
        recent=tuple(styles.recent),
        size=size,
        value=sizes.of_mark(size, mark) if size else 0,
        actions=(
            Action("duplicate", tr("Duplicate")),
            Action("delete", tr("Delete"), danger=True),
        ),
    )
