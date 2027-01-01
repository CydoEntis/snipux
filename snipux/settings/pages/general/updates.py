"""The Updates card: whether there is one, and how Snipux looks for them."""

from __future__ import annotations

from PySide6.QtCore import Signal

from .... import __version__, setup_desktop, updates
from ....i18n import tr
from ... import kit
from ...page import Page
from .channel import channel_row


class UpdateRow(kit.SettingRow):
    """Where updates stand, and the one thing to do about it."""

    requested = Signal()

    def __init__(self):
        self.button = kit.Button(tr("Check now"))
        super().__init__(
            tr("Check for updates"),
            tr("You have {version}.", version=updates.shown(__version__)), self.button,
        )
        self.button.clicked.connect(self.requested)

    def show_standing(self, standing) -> None:
        """`standing` is `app.updating.standing.Standing`."""
        self.label.setText(standing.heading)
        self.set_description(standing.note)
        self.button.setText(standing.button)
        self.button.setAccessibleName(standing.button)
        self.button.setEnabled(not standing.busy)
        self.button.set_primary(bool(standing.version))


def updates_card(page: Page, *more: kit.SettingRow) -> kit.Card:
    page.update_row = UpdateRow()
    page.check_updates = kit.ToggleRow(
        tr("Check for updates automatically"),
        tr("Asks GitHub when Snipux starts and every few hours, and tells you when there is one."),
        setup_desktop.load_check_updates(page.config_dir),
    )
    page.bind(page.check_updates, "check_updates")
    return kit.Card(page.update_row, page.check_updates, channel_row(page), *more)
