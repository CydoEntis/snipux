"""Every combination this process holds, and which of them gives way."""

from __future__ import annotations

from snipux import setup_desktop
from snipux.i18n import tr
from snipux.setup_desktop.actions import bound_after, bound_before

from .hotkey import (
    DRAW_HOTKEY_ID,
    HISTORY_HOTKEY_ID,
    MEASURE_HOTKEY_ID,
    RECORD_HOTKEY_ID,
    REPLAY_HOTKEY_ID,
    SNIP_HOTKEY_ID,
    STEPS_HOTKEY_ID,
    TEXT_HOTKEY_ID,
    GlobalHotkey,
    find_conflict,
)

_ID_AND_JOB = {
    setup_desktop.SNIP: (SNIP_HOTKEY_ID, tr("start a snip")),
    setup_desktop.RECORD: (RECORD_HOTKEY_ID, tr("start a recording")),
    setup_desktop.HISTORY: (HISTORY_HOTKEY_ID, tr("show your recents")),
    setup_desktop.TEXT: (TEXT_HOTKEY_ID, tr("copy text off the screen")),
    setup_desktop.MEASURE: (MEASURE_HOTKEY_ID, tr("measure the screen")),
    setup_desktop.STEPS: (STEPS_HOTKEY_ID, tr("record steps")),
    setup_desktop.DRAW: (DRAW_HOTKEY_ID, tr("draw on the screen")),
    setup_desktop.REPLAY: (REPLAY_HOTKEY_ID, tr("save an instant replay")),
}


class Hotkeys:
    def __init__(self):
        self._hotkeys = {
            action: GlobalHotkey(hotkey_id, noun=action.label, does=does)
            for action, (hotkey_id, does) in _ID_AND_JOB.items()
        }

    def registered(self, action: setup_desktop.ShortcutAction) -> str | None:
        return self._hotkeys[action].registered

    def release(self, action: setup_desktop.ShortcutAction) -> str:
        return self._hotkeys[action].release()

    def bind(self, action: setup_desktop.ShortcutAction, shortcut: str | None) -> str:
        """Given the key of a shortcut that is bound after it, it takes it:
        that one gives way. Left held, Windows would refuse our own
        registration and name another application."""
        if shortcut is None:
            shortcut = setup_desktop.load_action_shortcut(action)
        for later in bound_after(action):
            if setup_desktop.same_shortcut(shortcut, self.registered(later)):
                self.release(later)
        return self._hotkeys[action].bind(shortcut)

    def bind_optional(self, action: setup_desktop.ShortcutAction, shortcut: str | None) -> str:
        """`bind` for one that may be off, and gives way to those before it."""
        if shortcut is None:
            shortcut = setup_desktop.load_action_shortcut(action)
        if shortcut is None:
            self.release(action)
            return tr("The {shortcut} is off.", shortcut=action.label)
        clash = self._clash(action, shortcut)
        if clash is not None:
            self.release(action)
            return clash + " " + tr("The {shortcut} was not bound.", shortcut=action.label)
        return self.bind(action, shortcut)

    def find_conflict(self, shortcut: str) -> str | None:
        return find_conflict(
            shortcut, [hotkey.registered for hotkey in self._hotkeys.values()]
        )

    def _clash(self, action: setup_desktop.ShortcutAction, shortcut: str) -> str | None:
        """Refused by name: asked, Windows would only say "already
        registered", which is true of our own registration and reads as
        somebody else's."""
        clash = setup_desktop.shortcut_clash(shortcut, action)
        if clash is not None:
            return clash
        for earlier in bound_before(action):
            if setup_desktop.same_shortcut(shortcut, self.registered(earlier)):
                return setup_desktop.already_the(shortcut, earlier)
        return None
