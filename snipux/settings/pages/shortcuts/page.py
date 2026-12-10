"""The Shortcuts page."""

from __future__ import annotations

from ....i18n import tr
from ...page import Page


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
        tr("Shortcut clashes"),
    )

    def build(self) -> None:
        pass
