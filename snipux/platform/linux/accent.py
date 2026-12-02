"""The accent colour of the desktop: Omarchy's theme, or GNOME's setting."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

_TIMEOUT_S = 2.0
_OMARCHY_THEME = "omarchy/current/theme"
# Where each Omarchy version keeps it, newest first. A theme's own file, so
# read as text and not trusted to be well-formed.
_OMARCHY_ACCENTS = (
    ("colors.toml", re.compile(r"""^\s*accent\s*=\s*["']#([0-9a-fA-F]{6})""", re.M)),
    ("hyprland.conf", re.compile(
        r"^\s*\$activeBorderColor\s*=\s*rgba?\(([0-9a-fA-F]{6})", re.M
    )),
)
# libadwaita's.
_GNOME = {
    "blue": "#3584e4", "teal": "#2190a4", "green": "#3a944a", "yellow": "#c88800",
    "orange": "#ed5b00", "red": "#e62d42", "pink": "#d56199", "purple": "#9141ac",
    "slate": "#6f8396",
}


def desktop_accent() -> str | None:
    return _omarchy() or _gnome()


def _omarchy() -> str | None:
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    for name, pattern in _OMARCHY_ACCENTS:
        try:
            text = (config / _OMARCHY_THEME / name).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        found = pattern.search(text)
        if found:
            return f"#{found.group(1).lower()}"
    return None


def _gnome() -> str | None:
    try:
        answered = subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.interface", "accent-color"],
            capture_output=True, text=True, timeout=_TIMEOUT_S, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return _GNOME.get(answered.stdout.strip().strip("'"))
