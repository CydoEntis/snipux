"""Whether the shortcut being chosen is already somebody else's.

What the window itself holds for the other shortcuts comes first: no desktop
knows of it until it is saved.

The rest is platform-specific (SNX-93): GNOME's custom keybindings are
introspectable, so
the banner can list every schema already bound to a combination by name
(`setup_desktop.find_shortcut_conflicts_named`); Windows has no such registry,
so `platform.current.find_shortcut_conflict()` -- the Windows Snipping Tool's
own Win+Shift+S, plus an actual `RegisterHotKey` probe for anything else
holding the key -- stands in instead. Both paths branch on
`HotkeyEventFilter.is_available()`, the same capability check `app`'s own
platform-dependent paths already use, not `sys.platform` directly. A Hyprland
session has its bindings in a file, which is read instead of asking GNOME.
"""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QWidget

from .. import platform, setup_desktop
from ..design import tokens
from ..i18n import tr
from ..platform.windows import HotkeyEventFilter
from ..winchrome import ui_font
from .style import rgba


# How what an optional shortcut does is reached without it.
_WITHOUT = {
    setup_desktop.RECORD: tr("Recording still starts from the overlay's Record switch."),
    setup_desktop.HISTORY: tr("Your recents still open from the tray."),
    setup_desktop.TEXT: tr("Copying text is still in the tray."),
    setup_desktop.MEASURE: tr("Measuring is still in the tray."),
    setup_desktop.STEPS: tr("Recording steps is still in the tray."),
    setup_desktop.DRAW: tr("Drawing on the screen is still in the tray."),
}


class ConflictBanner(QLabel):
    """The clear/clash box directly under the recorder.

    Under the field rather than in a tooltip or a dialog on Save, because a
    clash is information about the choice being made right now.
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWordWrap(True)
        self.setFont(ui_font(11.5, 400))

    def show_for(
        self,
        shortcut: str,
        action: setup_desktop.ShortcutAction = setup_desktop.SNIP,
        *others: str | None,
    ) -> None:
        """Say whether `shortcut` is clear for `action`, where `others` are
        what the window holds for the other Snipux shortcuts."""
        clash, text = _verdict(shortcut, action, others)
        win = tokens.Win
        fg = win.ERR_FG if clash else win.OK_FG
        bg, border = ("ERR_BG", "ERR_BORDER") if clash else ("OK_BG", "OK_BORDER")
        self.setText(text)
        self.setStyleSheet(
            f"color: {fg}; background: {rgba(bg)}; border: 1px solid {rgba(border)};"
            " border-radius: 8px; padding: 9px 11px;"
        )


def _verdict(
    shortcut: str,
    action: setup_desktop.ShortcutAction,
    others: tuple[str | None, ...],
) -> tuple[bool, str]:
    """Whether there is a clash, and what to say."""
    if not shortcut:
        return False, f"{tr('No shortcut.')} {_WITHOUT.get(action, '')}"
    if any(setup_desktop.same_shortcut(shortcut, other) for other in others):
        return True, "✕  " + tr(
            "{shortcut} is used by another shortcut here. One "
            "combination cannot do two things.",
            shortcut=shortcut,
        )
    if HotkeyEventFilter.is_available():
        return _windows_verdict(shortcut)
    if setup_desktop.is_hyprland_session():
        return _hyprland_verdict(shortcut)
    return _gnome_verdict(shortcut, action)


def _windows_verdict(shortcut: str) -> tuple[bool, str]:
    holder = platform.current.find_shortcut_conflict(shortcut)
    if holder is not None:
        return True, "✕  " + tr(
            "{shortcut} is already used by {holder}.", shortcut=shortcut, holder=holder
        )
    return False, "✓  " + tr("{shortcut} is free to register.", shortcut=shortcut)


def _hyprland_verdict(shortcut: str) -> tuple[bool, str]:
    holder = setup_desktop.find_hyprland_conflict(shortcut)
    if holder is not None:
        return True, "✕  " + tr(
            "{shortcut} is already {holder}. Snipux will not bind over it.",
            shortcut=shortcut, holder=holder,
        )
    return False, "✓  " + tr("No Hyprland binding uses {shortcut}.", shortcut=shortcut)


def _gnome_verdict(
    shortcut: str, action: setup_desktop.ShortcutAction
) -> tuple[bool, str]:
    conflicts = setup_desktop.find_shortcut_conflicts_named(shortcut)
    if not conflicts:
        return False, "✓  " + tr("No GNOME shortcut uses {shortcut}.", shortcut=shortcut)
    holder = conflicts[0][1]
    if action.optional:
        return True, "✕  " + tr(
            "{shortcut} is already {holder}. Snipux will not bind over it.",
            shortcut=shortcut, holder=holder,
        )
    return True, "✕  " + tr(
        "{shortcut} is already {holder}. GNOME will not warn you — it will "
        "just fire the wrong one.",
        shortcut=shortcut, holder=holder,
    )


def why_it_is_checked() -> str:
    """What the check can and cannot see, for under the banner."""
    if HotkeyEventFilter.is_available():
        return tr(
            "Windows keeps no registry of who owns a shortcut the way "
            "GNOME does, so this checks the one thing that is always "
            "already taken — the Windows Snipping Tool's own "
            "Win+Shift+S — and, for everything else, whether Windows "
            "itself refuses to register the combination."
        )
    return tr(
        "GNOME accepts two applications claiming the same combination "
        "without a word, then fires whichever it likes. This check is the "
        "only warning you get — and it cannot see applications that "
        "grab a key directly rather than through GNOME."
    )


def record_note() -> str:
    """What the record shortcut does, for under its banner."""
    note = tr(
        "Opens the same overlay already switched to Record: drag a region "
        "and it is armed to record. While a recording is running, this or the "
        "snip shortcut stops it."
    )
    return note + _altgr_note()


def history_note() -> str:
    """What the recents shortcut does, for under its banner."""
    return tr(
        "Shows what you copied and saved lately, as the clothesline or the "
        "stack (Tray & startup says which). Press it again to put it away."
    ) + _altgr_note()


_TOOL_NOTES = {
    setup_desktop.TEXT: tr(
        "Drag a box over anything on the screen, and the words in it are on "
        "the clipboard."
    ),
    setup_desktop.MEASURE: tr(
        "Hover over anything on the screen to see how big it is, or drag to "
        "measure a distance."
    ),
    setup_desktop.STEPS: tr(
        "Takes a numbered picture at each click until it is pressed again, "
        "for a how-to guide."
    ),
    setup_desktop.DRAW: tr(
        "Draw over everything on the screen, to show something on a call or "
        "in a recording. Press it again, or Esc, to stop."
    ),
}


def tool_note(action: setup_desktop.ShortcutAction) -> str:
    """What a tool's shortcut does, for under its banner."""
    return _TOOL_NOTES[action] + _altgr_note()


def _altgr_note() -> str:
    if not HotkeyEventFilter.is_available():
        return ""
    # AltGr is Ctrl+Alt to Windows, so on a layout that types with it
    # (German, French, Polish, ...) AltGr and the letter would fire this.
    # Said here because the defaults are exactly that shape.
    return " " + tr(
        "On keyboard layouts with AltGr, Windows treats AltGr as "
        "Ctrl+Alt, so AltGr and the same letter fires it too; choose "
        "another combination if that gets in the way of typing."
    )


def refused_by(shortcut: str, saved: str | None) -> str | None:
    """Who holds `shortcut`, which is `saved` on disk, where that can be told and so a Save must not go
    through: closing the window and reporting the failure only afterwards
    would look like a save that quietly did nothing.

    Windows, unlike GNOME, can actually tell a taken combination apart from
    a free one (see `find_shortcut_conflict`'s own docstring), which is why
    a clash is refused there and merely warned about above.
    """
    if not shortcut or not HotkeyEventFilter.is_available():
        return None
    # Only a *new* combination is checked. The probe cannot tell the
    # saved one apart from a registration this process failed to make
    # at startup, and refusing it then blocked every other setting too.
    if setup_desktop.same_shortcut(shortcut, saved):
        return None
    return platform.current.find_shortcut_conflict(shortcut)
