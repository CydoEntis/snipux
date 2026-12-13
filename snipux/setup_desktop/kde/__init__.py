"""KDE Plasma: the shortcuts as actions KDE's shortcut service reads, and the
desktop entry KWin's screenshot service looks for (docs/design/kde.md)."""

from . import screenshot_entry, shortcut_entry
from .session import is_kde_session
from .shortcuts import (
    bind_kde_shortcut,
    find_kde_conflict,
    kde_shortcut_is_set,
    remove_kde_shortcuts,
    unbind_kde_shortcut,
)

__all__ = [
    "bind_kde_shortcut",
    "find_kde_conflict",
    "is_kde_session",
    "kde_shortcut_is_set",
    "remove_kde_shortcuts",
    "screenshot_entry",
    "shortcut_entry",
    "unbind_kde_shortcut",
]
