"""What is on the rail: its slots, the tools each family holds, and the glyph
and name of each."""

from __future__ import annotations

from snipux import design
from snipux.i18n import tr

# The slots in order: a tool, or a family that shows its last used sibling.
SLOTS = ("select", "pen", "highlighter", "shapes", "markers", "text", "redact", "eraser")
# A family slot -> its tools as the drawer lists them. The first is what the
# slot shows until another is picked.
FAMILY_ORDER = {
    "shapes": ("rect", "ellipse", "arrow", "line", "callout"),
    "markers": ("step", "stamp"),
    "redact": ("blur", "pixelate", "blackout", "spotlight"),
}
# The three stamps the drawer offers beside Numbers; every stamp is behind
# its last button.
QUICK_STAMPS = ("check", "cross", "star")
_STAMP_ICONS = {"check": "markCheck", "cross": "markCross", "warning": "markAlert", "star": "star"}
_ICONS = {"select": "move", "spotlight": "eye"}


def icon_of(tool: str, stamp: str = "") -> str:
    """`stamp` is the kind in hand, for the stamp tool."""
    if tool == "stamp":
        return _STAMP_ICONS.get(stamp, "stamp")
    return _ICONS.get(tool, tool)


def name_of(tool: str) -> str:
    named = {"select": tr("Select and move"), "step": tr("Numbers"), "redact": tr("Blur")}
    return named.get(tool) or design.tokens.TOOL_NAMES[tool]
