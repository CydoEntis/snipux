"""The Watermark page: what the stills bar's watermark stamps."""

from __future__ import annotations

from pathlib import Path

from .. import setup_desktop
from ..design import tokens
from ..i18n import tr
from ..winchrome import SectionHeading
from .pane import Pane
from .radio import RadioGroup
from .text import note_label
from .watermarkimage import WatermarkImage
from .watermarktext import WatermarkText


class WatermarkPane(Pane):
    """A line of text, or an image.

    Only what the mark is. Whether it is on, its corner and its opacity
    are the bar's, picked per snip where its preview shows them, so none
    of that is here.
    """

    def __init__(self, config_dir: Path | None = None):
        super().__init__(config_dir)
        self.kind = RadioGroup(
            tokens.WATERMARK_KINDS, setup_desktop.load_watermark_kind(config_dir), self
        )
        self.text = WatermarkText(config_dir, self)
        self.image = WatermarkImage(config_dir, self)
        self.kind.changed.connect(self.edited)
        self.text.edited.connect(self._on_text_edited)
        self.image.chosen.connect(self._on_image_chosen)
        self.image.edited.connect(self.edited)
        self._lay_out()

    def _lay_out(self) -> None:
        mark, faint = tokens.WatermarkMetric, tokens.Win.TEXT_FAINT
        self._fill(
            SectionHeading(tr("Watermark")),
            note_label(
                tr(
                    "The watermark button on the stills bar stamps this on a snip, "
                    "in the corner and at the opacity picked there. It lands once, "
                    "when the snip is copied or saved, above everything drawn on it."
                ),
                faint,
            ),
            None,
            SectionHeading(tr("What the mark is")),
            self.kind.cards["text"],
            *self.text.widgets,
            None,
            self.kind.cards["image"],
            self.image.row,
            self.image.note,
            None,
            SectionHeading(tr("Size")),
            note_label(
                tr(
                    "Sized to the snip: {share}% of its shorter side, between "
                    "{low} and {high} pixels tall, and never stretched past an "
                    "image's own pixels.",
                    share=round(mark.MARK_H_SHARE * 100),
                    low=mark.MARK_H_MIN, high=mark.MARK_H_MAX,
                ),
                faint,
            ),
        )

    def _on_image_chosen(self) -> None:
        self.kind.choose("image")

    def _on_text_edited(self) -> None:
        # Typing a mark, or styling it, is choosing to stamp text.
        self.kind.choose("text")
        self.edited.emit()

    def values(self) -> dict:
        return {"watermark_kind": self.kind.value(), **self.text.values()}

    def write_files(self) -> str:
        return "" if self.image.save() else self.cannot_write()
