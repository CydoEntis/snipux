"""The Privacy page."""

from __future__ import annotations

from ....i18n import tr
from ...page import Page


class PrivacyPage(Page):
    identifier = "privacy"
    name = tr("Privacy")
    summary = tr("What Hide sensitive blurs out of a snip.")
    icon = "eyeOff"
    search = (
        tr("Words to hide"),
        tr("Field names"),
        tr("Patterns (regex)"),
        tr("hide-list.txt"),
        tr("Hide sensitive"),
    )

    def build(self) -> None:
        pass
