"""What the rail holds and what each tool's pop-up offers. No widgets."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt

from ...design import tokens
from ...i18n import tr

SELECT = tokens.SELECT_TOOL
EYEDROPPER = "eyedropper"
SHAPES = ("rect", "ellipse", "arrow", "line")
HIDES = ("blur", "pixelate", "blackout")
# On the rail only while in hand: they are picked from the ⋯ menu.
EXTRAS = ("spotlight", "callout", "stamp")
# A rail button that stands for whichever of several tools was used last.
GROUPS = {"shape": SHAPES, "hide": HIDES}
SLOTS = (SELECT, "pen", "highlighter", "shape", "step", "text", "hide", "eraser")
TOOLS = (SELECT, "pen", "highlighter", *SHAPES, "step", "text", *HIDES,
         "eraser", EYEDROPPER, *EXTRAS)

MAIN_COLOURS = (
    ("#ffd84d", tr("Yellow")), ("#ff5d52", tr("Red")), ("#4aa8ff", tr("Blue")),
    ("#8fd14f", tr("Green")), ("#f4f4f5", tr("White")), ("#17181b", tr("Black")),
)
MORE_COLOURS = (
    ("#ff9f43", tr("Orange")), ("#a78bfa", tr("Violet")), ("#5ad1e6", tr("Cyan")),
    ("#f472b6", tr("Pink")),
)
DEFAULT_COLOUR = MAIN_COLOURS[0][0]
RECENT_COLOURS = 4

COLOURED = ("pen", "highlighter", *SHAPES, "step", "text", "callout", "stamp")


@dataclass(frozen=True)
class Size:
    """A tool's one slider. `kind` says which of a style's or a mark's fields
    it moves; the numbers are what the slider reads, in the picture's pixels
    (percent for a spotlight's dim)."""

    kind: str
    label: str
    low: int
    high: int
    default: int

    def clamp(self, value: int) -> int:
        return max(self.low, min(value, self.high))


_THICKNESS = Size("stroke", tr("Thickness"), 1, 24, 4)
_STRENGTH = Size("strength", tr("Strength"), 2, 24, 8)
SIZES = {
    "pen": _THICKNESS,
    **{shape: _THICKNESS for shape in SHAPES},
    "callout": _THICKNESS,
    "highlighter": Size("highlight", tr("Width"), 6, 40, 18),
    "step": Size("step", tr("Size"), 16, 56, 30),
    "text": Size("text", tr("Text size"), 10, 48, 18),
    "blur": _STRENGTH,
    "pixelate": _STRENGTH,
    "spotlight": Size("dim", tr("Dim"), 10, 90, 55),
}

NAMES = {
    SELECT: tr("Move"), "pen": tr("Pen"), "highlighter": tr("Highlighter"),
    "rect": tr("Rectangle"), "ellipse": tr("Ellipse"), "arrow": tr("Arrow"),
    "line": tr("Straight line"), "step": tr("Numbered step"), "text": tr("Text"),
    "hide": tr("Hide"), "eraser": tr("Eraser"), "spotlight": tr("Spotlight"),
    "callout": tr("Callout"), "stamp": tr("Stamp"),
}
# The letter each tool's tooltip names.
KEYS = {
    SELECT: "V", "pen": "P", "highlighter": "H", "rect": "R", "ellipse": "O",
    "arrow": "A", "line": "L", "step": "N", "text": "T", "hide": "B",
    "eraser": "E", "spotlight": "S", "stamp": "K", EYEDROPPER: "I",
}
KEY_CODES = {getattr(Qt.Key, f"Key_{letter}"): tool for tool, letter in KEYS.items()}
KEY_CODES[Qt.Key.Key_M] = SELECT
CROP_KEY = Qt.Key.Key_C

ICONS = {
    SELECT: "move", "blur": "blur", "pixelate": "mask", "blackout": "blackout",
    "spotlight": "spotlight",
}


def icon_of(tool: str) -> str:
    return ICONS.get(tool, tool)


def slot_of(tool: str) -> str:
    """The rail button `tool` lights."""
    for slot, tools in GROUPS.items():
        if tool in tools:
            return slot
    return "extra" if tool in EXTRAS else tool
