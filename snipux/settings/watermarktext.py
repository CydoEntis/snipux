"""The text the watermark stamps, and how it looks."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QSizePolicy, QWidget

from .. import design, setup_desktop
from ..design import tokens
from ..i18n import tr
from ..shapes import Watermark
from ..winchrome import ui_font
from .rows import SwitchRow
from .style import field_style
from .watermarkcolour import WatermarkColour
from .watermarkcontrols import FontCombo, PreviewLabel, style_label


class WatermarkText(QObject):
    """The text, its colour, font and plate, and a preview of it on a light
    and a dark ground -- a colour only means something against what it will
    land on, and a watermark lands on both.

    `widgets` are for the page to place, in order.
    """

    edited = Signal()

    def __init__(self, config_dir: Path | None, parent: QObject):
        super().__init__(parent)
        self.field = _text_field(setup_desktop.load_watermark_text(config_dir))
        self.colour = WatermarkColour(setup_desktop.load_watermark_color(config_dir))
        self.font = FontCombo(setup_desktop.load_watermark_font(config_dir))
        self.backing = SwitchRow(
            tr("Dark box behind the text"),
            tr(
                "Keeps light text readable on a light snip. Off, the text gets a "
                "thin edge in the opposite shade instead."
            ),
            setup_desktop.load_watermark_backing(config_dir),
        )
        self.preview = _preview_label()
        self.widgets = [
            self.field, self.colour, self._font_row(), self.backing, self.preview
        ]

        # `textEdited`, not `textChanged`: only typing is an edit.
        self.field.textEdited.connect(self.edited)
        self.field.textChanged.connect(self.refresh_preview)
        self.colour.changed.connect(self._on_styled)
        self.font.currentIndexChanged.connect(self._on_styled)
        self.backing.switch.toggled.connect(self._on_styled)
        # Repainted as the page gets its real width, which a label only has
        # after the first layout.
        self.preview.resized.connect(self.refresh_preview)
        self.refresh_preview()

    def _font_row(self) -> QWidget:
        widget = QWidget()
        row = QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(tokens.WatermarkMetric.SWATCH_GAP)
        row.addWidget(style_label(tr("Font")))
        row.addWidget(self.font)
        row.addStretch()
        return widget

    def values(self) -> dict:
        return {
            "watermark_text": self.field.text(),
            "watermark_color": self.colour.value(),
            "watermark_font": self.font.family(),
            "watermark_backing": self.backing.switch.isChecked(),
        }

    def _on_styled(self) -> None:
        self.refresh_preview()
        self.edited.emit()

    def refresh_preview(self) -> None:
        preview = self.preview
        width = max(preview.width(), 2 * tokens.WatermarkMetric.THUMB_W)
        picture = _preview_picture(self._mark(), width, preview.window().devicePixelRatioF())
        preview.setPixmap(QPixmap.fromImage(picture))

    def _mark(self) -> Watermark:
        """The mark as the page would save it."""
        return Watermark(
            corner="tl",
            opacity=100,
            text=self.field.text() or self.field.placeholderText(),
            color=QColor(self.colour.value()),
            font_family=self.font.family(),
            backing=self.backing.switch.isChecked(),
        )


def _text_field(text: str) -> QLineEdit:
    field = QLineEdit(text)
    field.setPlaceholderText(tr("Your name, a team, a project"))
    field.setMaxLength(tokens.WatermarkMetric.TEXT_MAX_CHARS)
    field.setFont(ui_font(12.5, 400))
    field.setFixedHeight(tokens.WinMetric.CONTROL_H)
    field.setStyleSheet(field_style())
    field.setAccessibleName(tr("Watermark text"))
    return field


def _preview_label() -> PreviewLabel:
    preview = PreviewLabel()
    preview.setFixedHeight(tokens.WatermarkMetric.PREVIEW_H)
    preview.setMinimumWidth(2 * tokens.WatermarkMetric.THUMB_W)
    # Ignored, or the picture painted for one width would hold the page to it.
    preview.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
    return preview


def _preview_picture(watermark: Watermark, width: int, ratio: float) -> QImage:
    """`watermark` on a light ground and a dark one, `width` logical pixels
    across at `ratio` pixels to each."""
    height = tokens.WatermarkMetric.PREVIEW_H
    image = QImage(
        round(width * ratio), round(height * ratio), QImage.Format.Format_ARGB32_Premultiplied
    )
    image.setDevicePixelRatio(ratio)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    half = width / 2
    radius = tokens.WinMetric.CONTROL_RADIUS
    for index, ground in enumerate(("PREVIEW_LIGHT", "PREVIEW_DARK")):
        area = QRectF(index * half, 0, half, height)
        painter.setBrush(design.watermark_color(ground))
        painter.setPen(QPen(QColor(tokens.Win.FIELD_BORDER), 1))
        painter.drawRoundedRect(area.adjusted(1, 1, -1, -1), radius, radius)
        # Laid out as on a snip this size, at 1:1, then shifted so the
        # mark sits in the middle of its ground rather than its corner.
        placed = watermark.rect(area)
        if placed is not None:
            shift = area.center() - placed.center()
            watermark.paint(painter, area.translated(shift))
    painter.end()
    return image
