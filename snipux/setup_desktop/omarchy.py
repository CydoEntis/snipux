"""The binds every Omarchy desk starts with.

They are loaded ahead of the user's own bindings.lua and are not in it, so a
key one of them holds has to be looked for here.
"""

from __future__ import annotations

from pathlib import Path

from .hyprconfig import binding_conflict, releases

DEFAULT_BINDINGS_DIR = Path("/usr/share/omarchy/default/hypr/bindings")


def default_conflict(user_text: str, shortcut: str) -> str | None:
    """The Omarchy default that already holds `shortcut`, and its file.

    One the user's own bindings.lua has taken off with `hl.unbind` is free
    again, which is how Omarchy says a default is to be replaced.
    """
    if releases(user_text, shortcut):
        return None
    try:
        files = sorted(DEFAULT_BINDINGS_DIR.glob("*.lua"))
    except OSError:
        return None
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        conflict = binding_conflict(text, shortcut, lua=True)
        if conflict is not None:
            return f"{conflict} ({path})"
    return None
