"""The General page."""

from __future__ import annotations

from ....i18n import tr
from ...page import Page


class GeneralPage(Page):
    identifier = "general"
    name = tr("General")
    summary = tr("How Snipux starts, where it lives, and how it looks.")
    icon = "sliders"
    search = (
        tr("Start with the session"),
        tr("Show a tray icon"),
        tr("Recent saves in the tray menu"),
        tr("Recents: clothesline or stack"),
        tr("Accent colour"),
        tr("Language"),
    )

    def build(self) -> None:
        pass
