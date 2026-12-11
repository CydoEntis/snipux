"""The Markup page: annotation, per-tool defaults and the watermark, a module
each."""

from __future__ import annotations

from ....i18n import tr
from ...page import Page
from . import annotation, tooldefaults, watermark


class MarkupPage(Page):
    identifier = "markup"
    name = tr("Markup")
    summary = tr("How the drawing tools start, and the mark stamped on snips.")
    icon = "pen"
    search = (*annotation.SEARCH, *tooldefaults.SEARCH, *watermark.SEARCH)

    def build(self) -> None:
        self.annotation = annotation.AnnotationGroup(self)
        self.tool_defaults = tooldefaults.ToolDefaultsGroup(self)
        self.watermark = watermark.WatermarkGroup(self)
        self.annotation.ink_changed.connect(self.tool_defaults.follow_ink)
