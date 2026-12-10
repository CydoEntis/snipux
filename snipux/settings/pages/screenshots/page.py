"""The Screenshots page."""

from __future__ import annotations

from ....i18n import tr
from ...page import Page


class ScreenshotsPage(Page):
    identifier = "screenshots"
    name = tr("Screenshots")
    summary = tr("What happens once you've dragged a region, and where snips are saved.")
    icon = "brackets"
    search = (
        tr("After you select a region"),
        tr("Finish with copy or save"),
        tr("Shutter sound"),
        tr("Screenshot folder"),
        tr("Screenshot filename"),
    )

    def build(self) -> None:
        pass
