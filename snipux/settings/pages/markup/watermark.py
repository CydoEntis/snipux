"""Markup's Watermark group: what the stills bar's watermark stamps.

Only what the mark is. Whether it is on, its corner and its opacity are the
bar's, picked per snip.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt
from PySide6.QtWidgets import QBoxLayout, QVBoxLayout, QWidget

from .... import setup_desktop
from ....design import tokens
from ....i18n import tr
from ....shapes import Watermark
from ... import kit
from ...page import Page
from .watermarkimage import WatermarkImage
from .watermarkpreview import WatermarkPreview
from .watermarktext import WatermarkText

SEARCH = (
    tr("Watermark"),
    tr("Dark box behind the text"),
    tr("Watermark font"),
)

# Under this the preview goes below the fields instead of beside them.
_SIDE_BY_SIDE_W = 540


class _Columns(QWidget):
    def __init__(self, group: WatermarkGroup, left: QWidget, right: QWidget):
        super().__init__()
        self.group = group
        self._line = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self._line.setContentsMargins(0, 0, 0, 0)
        self._line.setSpacing(20)
        self._line.addWidget(left, 1)
        self._line.addWidget(right, 1)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._line.setDirection(
            QBoxLayout.Direction.LeftToRight if self.width() >= _SIDE_BY_SIDE_W
            else QBoxLayout.Direction.TopToBottom
        )


class WatermarkGroup(QObject):
    """Adds its sections to `page`, and saves through it."""

    def __init__(self, page: Page):
        super().__init__(page)
        self.page = page
        labels = {value: text for value, text, _note in tokens.WATERMARK_KINDS}
        self.kind = kit.Segmented(
            list(labels.items()),
            setup_desktop.load_watermark_kind(page.config_dir),
            tr("Watermark type"),
        )
        self.text = WatermarkText(page)
        self.image = WatermarkImage(page)
        self.preview = WatermarkPreview(self.mark)
        page.bind(self.kind, "watermark_kind")
        self.kind.changed.connect(lambda _kind: self._show_kind())
        self.text.restyled.connect(self.preview.refresh)
        self.image.restyled.connect(self.preview.refresh)
        card = kit.Card(_Columns(self, self._fields(), self.preview), padding=(18, 18))
        self._show_kind()
        page.section(tr("Watermark"), card)

    def mark(self) -> Watermark | None:
        """The mark as a snip would get it."""
        chosen = self.image if self.kind.value() == "image" else self.text
        return chosen.mark()

    def _fields(self) -> QWidget:
        fields = QWidget()
        column = QVBoxLayout(fields)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(14)
        column.addWidget(self.kind, 0, Qt.AlignmentFlag.AlignLeft)
        column.addWidget(self.text)
        column.addWidget(self.image)
        column.addStretch()
        return fields

    def _show_kind(self) -> None:
        is_image = self.kind.value() == "image"
        self.text.setVisible(not is_image)
        self.image.setVisible(is_image)
        self.preview.refresh()
