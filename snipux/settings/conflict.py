"""Whether the shortcut being chosen is already somebody else's.

Platform-specific (SNX-93): GNOME's custom keybindings are introspectable, so
the banner can list every schema already bound to a combination by name
(`setup_desktop.find_shortcut_conflicts_named`); Windows has no such registry,
so `platform.current.find_shortcut_conflict()` -- the Windows Snipping Tool's
own Win+Shift+S, plus an actual `RegisterHotKey` probe for anything else
holding the key -- stands in instead. Both paths branch on
`HotkeyEventFilter.is_available()`, the same capability check `app.py`'s own
platform-dependent paths already use, not `sys.platform` directly.
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtWidgets import QLabel, QWidget

from .. import platform, setup_desktop
from ..design import tokens
from ..platform.windows import HotkeyEventFilter
from ..winchrome import _ui_font
from .style import rgba


class ConflictBanner(QLabel):
    """The clear/clash box directly under the recorder.

    Under the field rather than in a tooltip or a dialog on Save, because a
    clash is information about the choice being made right now.
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWordWrap(True)
        self.setFont(_ui_font(11.5, 400))

    def show_for(self, shortcut: str) -> None:
        if HotkeyEventFilter.is_available():
            clash, text = _windows_verdict(shortcut)
        else:
            clash, text = _gnome_verdict(shortcut)
        win = tokens.Win
        fg = win.ERR_FG if clash else win.OK_FG
        bg, border = ("ERR_BG", "ERR_BORDER") if clash else ("OK_BG", "OK_BORDER")
        self.setText(text)
        self.setStyleSheet(
            f"color: {fg}; background: {rgba(bg)}; border: 1px solid {rgba(border)};"
            " border-radius: 8px; padding: 9px 11px;"
        )


def _windows_verdict(shortcut: str) -> tuple[bool, str]:
    holder = platform.current.find_shortcut_conflict(shortcut)
    if holder is not None:
        return True, f"✕  {shortcut} is already used by {holder}."
    return False, f"✓  {shortcut} is free to register."


def _gnome_verdict(shortcut: str) -> tuple[bool, str]:
    conflicts = setup_desktop.find_shortcut_conflicts_named(shortcut)
    if conflicts:
        owner = conflicts[0][1]
        return True, (
            f"✕  {shortcut} is already {owner}. GNOME will not warn "
            "you — it will just fire the wrong one."
        )
    return False, f"✓  No GNOME shortcut uses {shortcut}."


def why_it_is_checked() -> str:
    """What the check can and cannot see, for under the banner."""
    if HotkeyEventFilter.is_available():
        return (
            "Windows keeps no registry of who owns a shortcut the way "
            "GNOME does, so this checks the one thing that is always "
            "already taken — the Windows Snipping Tool's own "
            "Win+Shift+S — and, for everything else, whether Windows "
            "itself refuses to register the combination."
        )
    return (
        "GNOME accepts two applications claiming the same combination "
        "without a word, then fires whichever it likes. This check is the "
        "only warning you get — and it cannot see applications that "
        "grab a key directly rather than through GNOME."
    )


def refused_by(shortcut: str, config_dir: Path | None) -> str | None:
    """Who holds `shortcut`, where that can be told and so a Save must not go
    through: closing the window and reporting the failure only afterwards
    would look like a save that quietly did nothing.

    Windows, unlike GNOME, can actually tell a taken combination apart from
    a free one (see `find_shortcut_conflict`'s own docstring), which is why
    a clash is refused there and merely warned about above.
    """
    if not HotkeyEventFilter.is_available():
        return None
    # Only a *new* combination is checked. The probe cannot tell the
    # saved one apart from a registration this process failed to make
    # at startup, and refusing it then blocked every other setting too.
    normalise = setup_desktop.normalise_shortcut
    if normalise(shortcut) == normalise(setup_desktop.load_shortcut(config_dir)):
        return None
    return platform.current.find_shortcut_conflict(shortcut)
