"""What is on the rail: its slots, the tools each family holds, and the glyph
and name of each."""

from __future__ import annotations

from snipux import design
from snipux.i18n import tr

# The slots in order: a tool, or a family that shows its last used sibling.
SLOTS = ("select", "pen", "highlighter", "shapes", "markers", "text", "redact", "eraser")
# The slots whose click opens a menu as well as arming their tool.
MENU_SLOTS = ("shapes", "markers", "redact")
# A family slot -> its tools as the flyout lists them. The first is what the
# slot shows until another is picked, except Blur's, which is blur.
FAMILY_ORDER = {
    "shapes": ("rect", "ellipse", "arrow", "line", "callout"),
    "markers": ("step", "stamp"),
    "redact": ("blur", "pixelate", "blackout", "spotlight"),
}
REDACT_FLYOUT = ("pixelate", "blur", "blackout", "spotlight")
# The three stamps the Markers flyout offers beside Numbers; every stamp is
# behind its last button.
QUICK_STAMPS = ("check", "cross", "warning")
_STAMP_ICONS = {"check": "markCheck", "cross": "markCross", "warning": "markAlert"}
_ICONS = {"select": "move", "spotlight": "eye"}


def icon_of(tool: str, stamp: str = "") -> str:
    """`stamp` is the kind in hand, for the stamp tool."""
    if tool == "stamp":
        return _STAMP_ICONS.get(stamp, "stamp")
    return _ICONS.get(tool, tool)


def name_of(tool: str) -> str:
    named = {"select": tr("Select and move"), "step": tr("Numbers"), "redact": tr("Blur")}
    return named.get(tool) or design.tokens.TOOL_NAMES[tool]
