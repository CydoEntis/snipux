"""The Updates page: whether there is one, and what each version changed."""

from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from .... import updates
from ....i18n import tr
from ... import kit
from ...page import Page
from .changes import Changes
from .standing import updates_card


class UpdatesPage(Page):
    identifier = "updates"
    name = tr("Updates")
    summary = tr("The version you have, and what is new in it.")
    icon = "save"
    search = (
        tr("Check for updates"),
        tr("Check for updates automatically"),
        tr("Updates: stable or nightly"),
        tr("What's new"),
    )

    def build(self) -> None:
        self.add(updates_card(self), gap=20)
        self.all_releases = kit.Button(tr("All versions"), small=True)
        self.all_releases.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(updates.ALL_RELEASES_URL))
        )
        self.changes = Changes(updates.newest_changes())
        self.section(tr("What's new"), self.changes, trailing=self.all_releases)
        # A pip install does not carry the changelog.
        self.changes.setVisible(bool(self.changes.releases))
