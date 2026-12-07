"""The bar in the tools' place while a crop is being set."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ... import design, glass
from ...design import tokens
from ...toolbar import BarChrome
from ...winchrome import mono_font
from ..rowbutton import RowButton
from ...i18n import tr

_M = tokens.BarMetric


class CropBar(BarChrome):
    """Its buttons are what there is to connect to."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedHeight(_M.ROW_H)
        self.size_label = QLabel()
        self.size_label.setFont(mono_font(11.5))
        self.size_label.setStyleSheet(
            f"color: {tokens.Win.TEXT_SECONDARY}; background: transparent;"
        )
        self.done_button = RowButton(tr("Crop"), "Enter", edge="left")
        self.whole_button = RowButton(tr("Whole picture"), flat=True)
        self.cancel_button = RowButton(tr("Cancel"), "Esc", flat=True)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 0, 8, 0)
        row.setSpacing(8)
        row.addWidget(self.size_label)
        row.addSpacing(6)
        for button in (self.done_button, self.whole_button, self.cancel_button):
            row.addWidget(button)

    def show_size(self, kept: QSize, whole: QSize) -> None:
        text = f"{kept.width()} × {kept.height()}"
        if kept != whole:
            text = tr("{kept} of {whole}", kept=text, whole=f"{whole.width()} × {whole.height()}")
        self.size_label.setText(text)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = glass.rounded(rect, _M.RADIUS)
        self.glass.paint(painter, path, design.bar_color("BAR_BG"))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(design.bar_color("BAR_BORDER"))
        painter.drawPath(path)
        painter.end()
