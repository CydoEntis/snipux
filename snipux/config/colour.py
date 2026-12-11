"""Colours as the config file keeps them, and the custom inks used lately."""

from __future__ import annotations

import re
from pathlib import Path

from . import store

_HEX_COLOR = re.compile(r"#[0-9a-fA-F]{6}")
# How many custom inks the overlay's style popup offers again.
RECENT_COLOURS_MAX = 3


def hex_or_none(value) -> str | None:
    """`value` as a lowercase `#rrggbb`, or None for anything else."""
    if isinstance(value, str) and _HEX_COLOR.fullmatch(value.strip()):
        return value.strip().lower()
    return None


def load_recent_colours(config_dir: Path | None = None) -> list[str]:
    """The custom inks picked lately, newest first."""
    stored = store.read(config_dir).get("recent_colours")
    if not isinstance(stored, list):
        return []
    colours = [colour for colour in map(hex_or_none, stored) if colour is not None]
    return colours[:RECENT_COLOURS_MAX]


def add_recent_colour(colour: str, config_dir: Path | None = None) -> bool:
    picked = hex_or_none(colour)
    if picked is None:
        return False
    others = [each for each in load_recent_colours(config_dir) if each != picked]
    return store.write("recent_colours", [picked, *others][:RECENT_COLOURS_MAX], config_dir)
