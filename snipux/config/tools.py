"""The annotation tools: which one the bar opens with, and what each starts
with."""

from __future__ import annotations

from pathlib import Path

from ..design import tokens
from . import store
from .colour import hex_or_none


def load_remember_tool(config_dir: Path | None = None) -> bool:
    return store.read(config_dir).get("remember_tool") is True


def save_remember_tool(enabled: bool, config_dir: Path | None = None) -> bool:
    return store.write("remember_tool", bool(enabled), config_dir)


def load_default_tool(config_dir: Path | None = None) -> str:
    """The tool Settings says the stills bar opens with, or
    `tokens.OPENING_TOOL_NONE` for none at all."""
    stored = store.read(config_dir).get("default_tool")
    return stored if stored in tokens.OPENING_TOOLS else tokens.OPENING_TOOL_DEFAULT


def save_default_tool(tool: str, config_dir: Path | None = None) -> bool:
    return store.write("default_tool", tool, config_dir)


def save_last_tool(tool: str, config_dir: Path | None = None) -> bool:
    return store.write("last_tool", tool, config_dir)


def load_last_stamp(config_dir: Path | None = None) -> str:
    """The stamp picked last, which the stamp tool puts down until another is."""
    stored = store.read(config_dir).get("last_stamp")
    return stored if stored in tokens.STAMP_KINDS else tokens.STAMP_DEFAULT


def save_last_stamp(kind: str, config_dir: Path | None = None) -> bool:
    return store.write("last_stamp", kind, config_dir)


def load_opening_tool(config_dir: Path | None = None) -> str:
    """The tool the stills bar should arm when it first comes up.

    The last tool a snip ended on when "Remember my last tool" is on, and
    Settings' choice otherwise -- which is also what a remembering user gets
    before any snip has ended on a tool. One read of the config, because the
    overlay asks this while it is going up, on the path #76 timed.
    """
    document = store.read(config_dir)
    last = document.get("last_tool")
    if document.get("remember_tool") is True and last in tokens.OPENING_TOOLS:
        return last
    stored = document.get("default_tool")
    return stored if stored in tokens.OPENING_TOOLS else tokens.OPENING_TOOL_DEFAULT


def load_default_ink(config_dir: Path | None = None) -> str | None:
    """The colour every coloured tool starts with, or None for each tool's
    own (`tokens.DEFAULT_STYLE`)."""
    return hex_or_none(store.read(config_dir).get("default_ink"))


def save_default_ink(colour: str | None, config_dir: Path | None = None) -> bool:
    return store.write("default_ink", hex_or_none(colour), config_dir)


# What each section of a tool's style popover can hold, colours aside.
_RANGES = {"size": tokens.STROKE_RANGE, "strength": tokens.STRENGTH_RANGE}
_CHOICES = {
    "dash": {value for value, _pattern, _label in tokens.DASH_CYCLE},
    "fill": {value for value, _label in tokens.FILL_CYCLE},
    "snap": {value for value, _label in tokens.SNAP_CYCLE},
}


def clean_tool_defaults(raw) -> dict[str, dict]:
    """Keep only what each tool's style popover offers
    (`tokens.STYLE_SECTIONS`), each value one it could have picked there.

    Keys are the section names (`color`, `size`, `dash`, `fill`,
    `strength`, `snap`). A hand-edited config, or one written before a
    tool lost a section, loses the entries that no longer mean anything
    rather than breaking the overlay that reads them.
    """
    if not isinstance(raw, dict):
        return {}
    cleaned: dict[str, dict] = {}
    for tool, fields in raw.items():
        if not isinstance(fields, dict):
            continue
        kept = {
            section: _valid_value(section, fields.get(section))
            for section in tokens.STYLE_SECTIONS.get(tool) or ()
        }
        kept = {section: value for section, value in kept.items() if value is not None}
        if kept:
            cleaned[tool] = kept
    return cleaned


def _valid_value(section: str, value):
    """`value` as `section` keeps it, or None where it could not have been
    picked there."""
    if section == "color":
        return hex_or_none(value)
    if section in _RANGES:
        return value if _int_within(value, _RANGES[section]) else None
    return value if value in _CHOICES.get(section, ()) else None


def _int_within(value, bounds: tuple[int, int]) -> bool:
    low, high = bounds
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def load_tool_defaults(config_dir: Path | None = None) -> dict[str, dict]:
    """Each tool's own saved defaults, as `clean_tool_defaults` keeps them."""
    return clean_tool_defaults(store.read(config_dir).get("tool_defaults"))


def save_tool_defaults(defaults: dict[str, dict], config_dir: Path | None = None) -> bool:
    return store.write("tool_defaults", clean_tool_defaults(defaults), config_dir)


def load_style_defaults(config_dir: Path | None = None) -> tuple[str | None, dict[str, dict]]:
    """`(default_ink, tool_defaults)` from one read of the config, for
    `marks.ToolStyles.configure` as a window opens."""
    document = store.read(config_dir)
    return (
        hex_or_none(document.get("default_ink")),
        clean_tool_defaults(document.get("tool_defaults")),
    )
