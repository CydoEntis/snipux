"""Markup's Watermark group."""

from __future__ import annotations

from ....i18n import tr
from ...page import Page

SEARCH = (
    tr("Watermark"),
    tr("Dark box behind the text"),
)


class WatermarkGroup:
    """Adds its sections to `page`, and saves through it."""

    def __init__(self, page: Page):
        self.page = page
