"""Markup's Annotation group: what the overlay opens with."""

from __future__ import annotations

from ....i18n import tr
from ...page import Page

SEARCH = (
    tr("Overlay opens with (tool)"),
    tr("Remember last tool"),
    tr("Ink colour"),
    tr("Hint bar"),
)


class AnnotationGroup:
    """Adds its sections to `page`, and saves through it."""

    def __init__(self, page: Page):
        self.page = page
