"""The bar's one accent-filled control."""

from __future__ import annotations

import math

from PyQt6.QtCore import QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFontMetricsF, QPainter
from PyQt6.QtWidgets import QWidget

from snipux import design
from snipux.design import tokens

from .painting import flow_font


class _ActionButton(QWidget):
    """The bar's one accent-filled control, at the left end (rule 3).

    Built to the stills bar's split button's face (`overlay._SplitAction`)
    -- the same padding, glyph box and label face -- so the two bars'
    primary actions read as one control, which they did not while this one
    kept the flow handoff's larger face and an inline `↵`.
    """

    clicked = pyqtSignal()

    def __init__(
        self,
        label: str,
        *,
        glyph: str | None = None,
        shortcut: str = "",
        tone: str = "accent",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._label = label
        self._glyph = glyph
        self._shortcut = shortcut
        self._tone = tone
        self._hovered = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(tokens.FlowMetric.BTN)
        self._relayout()

    def set_label(
        self, label: str, *, shortcut: str | None = None, glyph: str | None = "keep"
    ) -> None:
        self._label = label
        if shortcut is not None:
            self._shortcut = shortcut
        if glyph != "keep":
            self._glyph = glyph
        self._relayout()

    def set_tone(self, tone: str) -> None:
        self._tone = tone
        self.update()

    def _relayout(self) -> None:
        metric = tokens.BarMetric
        glyph_w = (metric.SPLIT_ICON + metric.SPLIT_GAP) if self._glyph else 0
        # Rounded up: a face a fraction of a pixel narrow clips the label's
        # last glyph.
        self.setFixedWidth(math.ceil(metric.SPLIT_PAD_H * 2 + glyph_w + self._text_width()))
        self.updateGeometry()
        self.update()

    def _text_width(self) -> float:
        width = QFontMetricsF(flow_font(*tokens.BarFont.SPLIT)).horizontalAdvance(self._label)
        if self._shortcut:
            width += QFontMetricsF(flow_font(11, 500, mono=True)).horizontalAdvance(
                f"  {self._shortcut}"
            )
        return width

    def sizeHint(self) -> QSize:
        return QSize(self.width(), tokens.FlowMetric.BTN)

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()

    def mousePressEvent(self, event) -> None:
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.clicked.emit()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        metric = tokens.BarMetric

        fill = design.flow_color("REC" if self._tone == "rec" else "ACCENT")
        if self._hovered:
            fill = fill.lighter(108)
        text = design.flow_color("REC_FG" if self._tone == "rec" else "ACCENT_FG")

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(QRectF(self.rect()), metric.BTN_RADIUS, metric.BTN_RADIUS)

        x = float(metric.SPLIT_PAD_H)
        if self._glyph:
            self._paint_glyph(painter, x, text)
            x += metric.SPLIT_ICON + metric.SPLIT_GAP
        self._paint_text(painter, x, text)
        painter.end()

    def _paint_glyph(self, painter: QPainter, x: float, colour: QColor) -> None:
        """Record is a filled circle rather than an icon -- the handoff is
        specific about it, because every icon set's "record" is a circle
        anyway and a stroked one reads as a radio button. Stop is the matching
        square: a circle beside the word "Stop" reads as record whatever the
        label says, which is the shape of mistake this whole redesign exists
        to stop making. Centred in the glyph box the stills split's icon sits
        in.
        """
        diameter = 10
        left = x + (tokens.BarMetric.SPLIT_ICON - diameter) / 2
        top = (self.height() - diameter) / 2
        painter.setBrush(colour)
        if self._glyph == "square":
            painter.drawRect(QRectF(left, top, diameter, diameter))
        else:
            painter.drawEllipse(QRectF(left, top, diameter, diameter))

    def _paint_text(self, painter: QPainter, x: float, colour: QColor) -> None:
        painter.setPen(colour)
        painter.setFont(flow_font(*tokens.BarFont.SPLIT))
        rect = QRectF(
            x, 0, self.width() - x - tokens.BarMetric.SPLIT_PAD_H, self.height()
        )
        painter.drawText(
            rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self._label
        )
        if self._shortcut:
            painter.setFont(flow_font(11, 500, mono=True))
            painter.drawText(
                rect,
                int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                self._shortcut,
            )
