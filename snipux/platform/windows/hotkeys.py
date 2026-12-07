"""Every combination this process holds, and which of them gives way."""

from __future__ import annotations

from snipux import setup_desktop
from snipux.setup_desktop.actions import bound_after, bound_before

from .hotkey import (
    DRAW_HOTKEY_ID,
    HISTORY_HOTKEY_ID,
    MEASURE_HOTKEY_ID,
    RECORD_HOTKEY_ID,
    SNIP_HOTKEY_ID,
    STEPS_HOTKEY_ID,
    TEXT_HOTKEY_ID,
    GlobalHotkey,
    find_conflict,
)

_ID_AND_JOB = {
    setup_desktop.SNIP: (SNIP_HOTKEY_ID, "start a snip"),
    setup_desktop.RECORD: (RECORD_HOTKEY_ID, "start a recording"),
    setup_desktop.HISTORY: (HISTORY_HOTKEY_ID, "show your recents"),
    setup_desktop.TEXT: (TEXT_HOTKEY_ID, "copy text off the screen"),
    setup_desktop.MEASURE: (MEASURE_HOTKEY_ID, "measure the screen"),
    setup_desktop.STEPS: (STEPS_HOTKEY_ID, "record steps"),
    setup_desktop.DRAW: (DRAW_HOTKEY_ID, "draw on the screen"),
}


class Hotkeys:
    def __init__(self):
        self._hotkeys = {
            action: GlobalHotkey(hotkey_id, noun=action.noun, does=does)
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
            return f"The {action.noun} is off."
        clash = self._clash(action, shortcut)
        if clash is not None:
            self.release(action)
            return f"{clash} The {action.noun} was not bound."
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
