"""The desktop entry KDE's shortcut service reads Snipux's shortcuts from.

Each bound shortcut is a desktop action whose `X-KDE-Shortcuts` is its keys
and whose `Exec=` is `snipux --snip` (or `--record`, ...). The service
(kglobalacceld) finds every application entry with such an action, takes the
keys, and runs the action when they are pressed -- the same command GNOME's
custom keybinding runs, which hands the request to the running Snipux. The
entry is hidden from menus; the service reads hidden ones too. They show in
System Settings, Shortcuts, under Snipux, where they can be changed.
"""

from __future__ import annotations

import re
from pathlib import Path

from ..actions import ACTIONS, ShortcutAction
from ..launcher import exec_argument
from .kglobalaccel import qt_shortcut

ENTRY = "snipux-shortcuts.desktop"

_ACTION_HEADER = re.compile(r"^\[Desktop Action ([^\]]+)\]$")


def action_name(action: ShortcutAction) -> str:
    """What System Settings lists it as: "Snip", "Copy text"."""
    return action.hypr_label.removeprefix("Snipux ").capitalize()


def action_id(action: ShortcutAction) -> list[str]:
    """How the shortcut service names it: entry, action, and both names."""
    return [ENTRY, action.name, "Snipux", action_name(action)]


def render(exec_path: Path, keys: dict[str, str]) -> str:
    """The entry for `keys`, by action name, in Snipux's own spelling."""
    launcher = exec_argument(exec_path)
    bound = [action for action in ACTIONS if keys.get(action.name)]
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Name=Snipux",
        "Comment=Snipux's global shortcuts",
        f"Exec={launcher} --settings",
        "Icon=snipux",
        "Terminal=false",
        "NoDisplay=true",
        "Actions=" + "".join(f"{action.name};" for action in bound),
    ]
    for action in bound:
        lines += [
            "",
            f"[Desktop Action {action.name}]",
            f"Name={action_name(action)}",
            f"Exec={launcher} {action.flag}",
            f"X-KDE-Shortcuts={qt_shortcut(keys[action.name])}",
        ]
    return "\n".join(lines) + "\n"


def read_keys(path: Path) -> dict[str, str]:
    """Each action's keys in the entry at `path`, as written there."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return {}
    keys: dict[str, str] = {}
    section = None
    for line in text.splitlines():
        header = _ACTION_HEADER.match(line.strip())
        if header:
            section = header.group(1)
        elif section and line.startswith("X-KDE-Shortcuts="):
            keys[section] = line.removeprefix("X-KDE-Shortcuts=").split(",")[0].strip()
    return keys
