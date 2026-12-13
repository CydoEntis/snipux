"""The Shortcuts page."""

from __future__ import annotations

from .... import setup_desktop
from ....i18n import tr
from ....pro import badge_text
from ... import kit
from ...page import Page
from . import clashes
from .row import ShortcutRow

_NOT_SET = tr("Not set")
_TRAY_ONLY = tr("Tray only")

# (heading, ((action, name, what it does, what an empty one says), ...))
_GROUPS = (
    (tr("Capture"), (
        (setup_desktop.SNIP, tr("Snip"), tr("Drag a region to capture it."), _NOT_SET),
        (setup_desktop.RECORD, tr("Record"),
         tr("Drag a region to record it. Press again to stop."), _NOT_SET),
        (setup_desktop.TEXT, tr("Copy text"),
         tr("Drag over anything and its words land on the clipboard."), _NOT_SET),
    )),
    (tr("Tools"), (
        (setup_desktop.HISTORY, tr("Recents"),
         tr("What you copied and saved lately. Press again to hide."), _NOT_SET),
        (setup_desktop.MEASURE, tr("Measure"),
         tr("Hover to see sizes, or drag to measure a distance."), _TRAY_ONLY),
        (setup_desktop.STEPS, tr("Make a how-to guide"),
         tr("A numbered picture at each click, for how-to guides."), _TRAY_ONLY),
        (setup_desktop.DRAW, tr("Draw on the live screen"),
         tr("Draw over everything. Press again, or Esc, to stop."), _TRAY_ONLY),
        (setup_desktop.REPLAY, tr("Save replay"),
         tr("Saves the last minutes, while Instant replay is on."), _TRAY_ONLY),
    )),
)


# The Snipux Pro feature a shortcut starts, where it starts one.
_PRO_ACTIONS = {setup_desktop.STEPS: "record_steps", setup_desktop.REPLAY: "instant_replay"}


def _key(action: setup_desktop.ShortcutAction) -> str:
    return "shortcut" if action is setup_desktop.SNIP else f"{action.name}_shortcut"


class ShortcutsPage(Page):
    identifier = "shortcuts"
    name = tr("Shortcuts")
    summary = tr("Global keys that work from anywhere. Click Change, then press the new combination.")
    icon = "keyboard"
    search = (
        tr("Snip shortcut"),
        tr("Record shortcut"),
        tr("Copy text shortcut"),
        tr("Recents shortcut"),
        tr("Measure shortcut"),
        tr("Record steps shortcut"),
        tr("Draw on screen shortcut"),
        tr("Save replay shortcut"),
        tr("Shortcut clashes"),
    )

    def build(self) -> None:
        self.rows: dict[setup_desktop.ShortcutAction, ShortcutRow] = {}
        for heading, entries in _GROUPS:
            self.section(heading, kit.Card(*[self._row(*entry) for entry in entries]))
        self.footnote = kit.description(clashes.footnote())
        self.add(self.footnote)
        self.refresh()

    def _row(self, action, name: str, note: str, unset: str) -> ShortcutRow:
        # The snip shortcut is the one there is always one of.
        badge = badge_text(_PRO_ACTIONS.get(action, ""))
        row = ShortcutRow(name, note, unset=unset, clearable=action.optional, badge=badge)
        row.listening_started.connect(self._stop_listening)
        row.chosen.connect(lambda shortcut: self.choose(action, shortcut))
        self.rows[action] = row
        return row

    def _stop_listening(self) -> None:
        for row in self.rows.values():
            row.stop()

    def _held(self) -> dict:
        return {
            action: setup_desktop.load_action_shortcut(action, self.config_dir)
            for action in self.rows
        }

    def _checker(self) -> clashes.Checker:
        return clashes.Checker({action: row.name for action, row in self.rows.items()})

    def refresh(self) -> None:
        """Show what is stored. Every row: each shortcut is what the others
        must not be, and a default one gives way to a key chosen elsewhere."""
        held, checker = self._held(), self._checker()
        for action, row in self.rows.items():
            row.show_keys(held[action])
            row.status.show_status(checker.status(action, held, row.unset))

    def choose(self, action: setup_desktop.ShortcutAction, shortcut: str) -> None:
        """Save `shortcut` ("" for none) as `action`'s, unless it is refused."""
        held = self._held()
        # Not a change, so nothing to refuse: Windows would otherwise turn
        # down the saved key where registering it at startup had failed.
        if shortcut == (held[action] or ""):
            return
        refusal = self._checker().refusal(shortcut, action, held) if shortcut else None
        if refusal is not None:
            self.rows[action].status.show_status(refusal)
            return
        self.save(_key(action), shortcut)
        self.refresh()

    def restyle(self) -> None:
        for row in self.rows.values():
            row.status.restyle()
            row.box.update()
