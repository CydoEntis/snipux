"""Markup's Per-tool defaults group: a table of every tool."""

from __future__ import annotations

from ....i18n import tr
from ...page import Page

SEARCH = (
    tr("Per-tool defaults"),
)


class ToolDefaultsGroup:
    """Adds its sections to `page`, and saves through it."""

    def __init__(self, page: Page):
        self.page = page
