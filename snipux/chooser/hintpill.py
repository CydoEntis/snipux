"""The hint line under the row."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget

from snipux import design, glass
from snipux.design import tokens

from .painting import TEXT_LEFT, chooser_font, draw_icon, text_advance


class _HintPill(QWidget):
    """The hint line under the row: the active mode's glyph and its next
    step, or what the hovered control does.

    Passive: nothing on it clicks, so a press on it is left to the drag
    underneath rather than swallowed.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        # A plain widget, not a `_Surface`, so it builds its own.
        self.glass = glass.Glass(self)
        metric = tokens.BarMetric
        pad_v, _pad_h = metric.HINT_PAD
        self._glyph = "crop"
        self._text = ""
        self.setFixedHeight(2 * metric.BORDER + 2 * pad_v + metric.HINT_ICON)

    @property
    def glyph(self) -> str:
        return self._glyph

    @property
    def text(self) -> str:
        return self._text

    def set_content(self, glyph: str, text: str) -> None:
        metric = tokens.BarMetric
        _pad_v, pad_h = metric.HINT_PAD
        self._glyph, self._text = glyph, text
        self.setFixedWidth(
            2 * metric.BORDER + 2 * pad_h + metric.HINT_ICON + metric.HINT_ICON_GAP
            + text_advance(text, tokens.BarFont.HINT)
        )
        self.update()

    def paintEvent(self, event) -> None:
        metric = tokens.BarMetric
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = glass.rounded(rect, metric.HINT_RADIUS)
        self.glass.paint(painter, path, design.bar_color("HINT_BG"))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(design.bar_color("HINT_BORDER"))
        painter.drawPath(path)
        _pad_v, pad_h = metric.HINT_PAD
        x = metric.BORDER + pad_h
        draw_icon(
            painter, self._glyph, design.bar_color("ACCENT_SOFT"),
            x, (self.height() - metric.HINT_ICON) / 2, metric.HINT_ICON,
        )
        x += metric.HINT_ICON + metric.HINT_ICON_GAP
        painter.setFont(chooser_font(tokens.BarFont.HINT))
        painter.setPen(design.bar_color("HINT_FG"))
        painter.drawText(QRectF(x, 0, self.width() - x, self.height()), TEXT_LEFT, self._text)
        painter.end()
