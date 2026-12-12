"""The mark model and its undo/redo history, shared by every surface that can
be annotated.

`docs/design/handoff-windows.md` is explicit that the review window's Annotate
mode uses "the same mark model" as the overlay and "must not become a second
editor". This package is what makes that literally true: every surface drives
one `MarkStore`, so a fix to erase ordering or a change to what `clear` means
lands in all of them by construction rather than by remembering to.
"""

from .store import MarkStore
from .strokes import (
    FREEHAND_TOOLS,
    REDACTION_TOOLS,
    TWO_POINT_TOOLS,
    begin_stroke,
    extend_stroke,
    snap_to_text,
)
from .styles import (
    OPACITY_RANGE,
    PEN_OPACITY,
    STEP_SIZE_RANGE,
    TEXT_FONTS,
    TEXT_SIZE_DEFAULT,
    TEXT_SIZE_RANGE,
    ToolStyle,
    ToolStyles,
    session_styles,
)

__all__ = [
    "FREEHAND_TOOLS",
    "MarkStore",
    "OPACITY_RANGE",
    "PEN_OPACITY",
    "REDACTION_TOOLS",
    "STEP_SIZE_RANGE",
    "TEXT_FONTS",
    "TEXT_SIZE_DEFAULT",
    "TEXT_SIZE_RANGE",
    "TWO_POINT_TOOLS",
    "ToolStyle",
    "ToolStyles",
    "begin_stroke",
    "extend_stroke",
    "session_styles",
    "snap_to_text",
]
