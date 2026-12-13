"""Whether a combination is already somebody else's.

Snipux's own shortcuts come first, then whatever this desktop can be asked:
Hyprland's live bindings and its config, GNOME's settings, KDE's shortcut
service, or on Windows
whether it will let the combination be registered. Only Windows' answer, and
one key doing two jobs, stop a shortcut being saved; the rest is a warning.
"""

from __future__ import annotations

from dataclasses import dataclass

from .... import platform, setup_desktop
from ....i18n import tr
from ....platform.windows import HotkeyEventFilter

OK = "ok"
WARN = "warn"
UNSET = "unset"

HYPRLAND = "Hyprland"
KDE = "KDE Plasma"
GNOME = "GNOME"
WINDOWS = "Windows"

_ALIASES = {
    "enter": "return",
    "pgup": "prior",
    "page_up": "prior",
    "pgdown": "next",
    "page_down": "next",
    "del": "delete",
    "ins": "insert",
}


@dataclass(frozen=True)
class Status:
    kind: str
    text: str


def desktop() -> str:
    if HotkeyEventFilter.is_available():
        return WINDOWS
    if setup_desktop.is_hyprland_session():
        return HYPRLAND
    return KDE if setup_desktop.is_kde_session() else GNOME


def _comparable(shortcut: str) -> tuple[frozenset[str], str]:
    """So that Hyprland's `RETURN` is the `Return` a key press gives."""
    *modifiers, key = setup_desktop.human_shortcut(shortcut).split("+")
    return frozenset(modifiers), _ALIASES.get(key.lower(), key.lower())


class Checker:
    """One look at the desktop, asked about each shortcut in turn."""

    def __init__(self, names: dict):
        self.desktop = desktop()
        self._names = names   # action -> what its row is called
        live = platform.current.live_shortcuts() if self.desktop == HYPRLAND else None
        self._live = [(_comparable(keys), what) for keys, what in live or []]

    def status(self, action, held: dict, unset: str) -> Status:
        """What to say under `action`, where `held` is every shortcut."""
        shortcut = held[action]
        if not shortcut:
            return Status(UNSET, unset)
        twin = self._twin(shortcut, action, held)
        if twin is not None:
            return Status(WARN, tr("Same keys as {name}", name=twin))
        holder = self._holder(shortcut)
        if holder is None:
            return Status(OK, tr("No clash with {desktop}", desktop=self.desktop))
        if self.desktop == WINDOWS:
            return Status(WARN, tr("Used by {holder}", holder=holder))
        return Status(
            WARN, tr("Clashes with {desktop}: {holder}", desktop=self.desktop, holder=holder)
        )

    def refusal(self, shortcut: str, action, held: dict) -> Status | None:
        """Why `shortcut` must not be saved for `action`, or None."""
        keys = setup_desktop.human_shortcut(shortcut).replace("Control", "Ctrl")
        twin = self._twin(shortcut, action, held)
        if twin is not None:
            return Status(WARN, tr("Not changed: {keys} is the same as {name}", keys=keys, name=twin))
        if self.desktop != WINDOWS:
            return None
        holder = self._holder(shortcut)
        if holder is None:
            return None
        return Status(WARN, tr("Not changed: {keys} is used by {holder}", keys=keys, holder=holder))

    def _twin(self, shortcut: str, action, held: dict) -> str | None:
        for other, keys in held.items():
            if other is not action and setup_desktop.same_shortcut(shortcut, keys):
                return self._names[other]
        return None

    def _holder(self, shortcut: str) -> str | None:
        if self.desktop == WINDOWS:
            return platform.current.find_shortcut_conflict(shortcut)
        if self.desktop == GNOME:
            found = setup_desktop.find_shortcut_conflicts_named(shortcut)
            return found[0][1] if found else None
        if self.desktop == KDE:
            return setup_desktop.find_kde_conflict(shortcut)
        wanted = _comparable(shortcut)
        for keys, what in self._live:
            if keys == wanted:
                return what
        # The config too: it is what binding is refused over, and all there
        # is when `hyprctl` cannot be asked.
        return setup_desktop.find_hyprland_conflict(shortcut)


def footnote() -> str:
    """What the check can and cannot see."""
    if desktop() != WINDOWS:
        return tr(
            "{desktop} won't stop two apps claiming the same keys, so this check is "
            "your only warning. It can't see apps that grab keys directly.",
            desktop=desktop(),
        )
    return tr(
        "Windows keeps no list of who owns which keys, so Snipux checks the "
        "Snipping Tool's Win+Shift+S and whether Windows will let it take the "
        "combination."
    ) + " " + tr(
        "On keyboard layouts with AltGr, Windows treats AltGr as "
        "Ctrl+Alt, so AltGr and the same letter fires it too; choose "
        "another combination if that gets in the way of typing."
    )
