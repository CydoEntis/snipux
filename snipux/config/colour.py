"""A colour as the config file keeps one."""

from __future__ import annotations

import re

_HEX_COLOR = re.compile(r"#[0-9a-fA-F]{6}")


def hex_or_none(value) -> str | None:
    """`value` as a lowercase `#rrggbb`, or None for anything else."""
    if isinstance(value, str) and _HEX_COLOR.fullmatch(value.strip()):
        return value.strip().lower()
    return None
