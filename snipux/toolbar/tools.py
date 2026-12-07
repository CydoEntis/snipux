"""The tool vocabulary the bar and its hint strip share: each tool's name,
glyph, key and family."""

from __future__ import annotations

from PySide6.QtCore import Qt

from snipux import design
from snipux.i18n import tr


# Reverse of tokens.SHORTCUTS ("P" -> "pen"), so a button can look up its own
# key by tool name instead of every button re-scanning the forward mapping.
_TOOL_SHORTCUT_KEYS = {tool: key for key, tool in design.tokens.SHORTCUTS.items()}
_TOOL_SHORTCUT_KEYS[design.tokens.SELECT_TOOL] = design.tokens.SELECT_KEY

# tokens.SHORTCUTS keyed by Qt.Key code rather than letter (SNX-47), so a
# QKeyEvent.key() is looked up directly instead of going through
# event.text() -- which depends on locale/shift state in a way a letter's key
# code never does.
SHORTCUT_KEY_CODES = {
    getattr(Qt.Key, f"Key_{letter}"): tool for letter, tool in design.tokens.SHORTCUTS.items()
}
SELECT_KEY_CODE = getattr(Qt.Key, f"Key_{design.tokens.SELECT_KEY}")
REDACTION_KEY_CODE = getattr(Qt.Key, f"Key_{design.tokens.REDACTION_KEY}")

# What another click on a family's slot does, in the spec's own words.
FAMILY_TOOLTIP_TAILS = {
    "shapes": tr("click again for more shapes"),
    "redact": tr("click again to switch"),
    "stamp": tr("click again to choose one"),
}

# The slots with a menu off them: the families, and the stamp, which is one
# tool with a choice of what it puts down.
MENU_SLOTS = (*design.tokens.FAMILIES, "stamp")


def _tool_label(tool: str) -> str:
    """Human-facing text for a `tokens.TOOLS` entry.

    Mirrors editor's `_tool_label` (SNX-26) -- same title-casing -- over
    the redesign's plain string tool identifiers rather than the old `Tool`
    enum.
    """
    return tool.replace("_", " ").title()


# The pill beside the bar names a tool in a word where its full name is two.
_PILL_NAMES = {"rect": tr("Rect"), "line": tr("Line"), "step": tr("Step")}


def pill_label(tool: str) -> str:
    """What the pill beside the bar calls `tool`."""
    return _PILL_NAMES.get(tool) or design.tokens.TOOL_NAMES.get(tool, _tool_label(tool))


def tool_glyph(tool: str) -> str:
    """The glyph `tool` is drawn with: its own name, unless the handoff gave
    it another -- Pixelate is the `mask` glyph, and has no icon of its own.
    """
    return design.tokens.TOOL_GLYPHS.get(tool, tool)


def family_of(tool: str | None) -> str | None:
    """The family slot `tool` is a sibling in, or None for a tool that has a
    slot to itself.
    """
    for family, siblings in design.tokens.FAMILIES.items():
        if tool in siblings:
            return family
    return None


def tool_tooltip(tool: str) -> str:
    """The tool's name and the key that reaches it: "Pen — P".

    A redaction sibling names the key its family shares, since that is the
    key that gets there. A tool with no key would be named alone rather
    than beside a dash leading nowhere.
    """
    name = design.tokens.TOOL_NAMES.get(tool, _tool_label(tool))
    key = tool_key(tool)
    return f"{name} — {key}" if key else name


def tool_key(tool: str) -> str:
    """The key that reaches `tool`, or "" for one without."""
    if family_of(tool) == "redact":
        return design.tokens.REDACTION_KEY
    return _TOOL_SHORTCUT_KEYS.get(tool, "")


def bar_keys() -> list[str]:
    """Every tool key, in the order the bar's slots run -- the shapes
    family's letters where its slot is, and the redaction family's one key
    where that slot is.
    """
    keys = []
    for slot in design.tokens.STILLS_SLOTS:
        if slot == "redact":
            keys.append(design.tokens.REDACTION_KEY)
            continue
        for tool in design.tokens.FAMILIES.get(slot, [slot]):
            if tool in _TOOL_SHORTCUT_KEYS:
                keys.append(_TOOL_SHORTCUT_KEYS[tool])
    return keys
