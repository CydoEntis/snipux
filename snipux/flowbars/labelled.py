"""The controls of a bar that carry words: what they are set to, or what the
next click does."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter
from PySide6.QtWidgets import QWidget

from snipux import design
from snipux.design import tokens

from .buttons import _IconButton
from .painting import flow_font


class _WithLabel(_IconButton):
    """An icon button with a label beside its glyph, as wide as both need."""

    def __init__(self, icon_name: str, label: str, parent: QWidget | None = None):
        self._label = label
        super().__init__(icon_name, parent)
        self._relayout()

    def set_content(self, icon_name: str, label: str) -> None:
        self._icon_name = icon_name
        self._label = label
        self._relayout()

    def _relayout(self) -> None:
        raise NotImplementedError

    def _paint_labelled(self, painter: QPainter, font: QFont, room_after: int) -> QColor:
        """Paint the wash, the glyph and the label, which stops `room_after`
        short of the right edge. Returns the colour they are in."""
        metric = tokens.FlowMetric
        if self._hovered and self._enabled:
            self._paint_wash(painter, "ROW_HOVER_BG")
        tint = design.flow_color("TOOL_DISABLED_FG" if not self._enabled else "TOOL_IDLE_FG")
        x = float(metric.PAD)
        size = metric.ICON
        design.icon(self._icon_name, tint).paint(
            painter, round(x), (self.height() - size) // 2, size, size
        )
        x += size + 6

        painter.setFont(font)
        painter.setPen(tint)
        painter.drawText(
            QRectF(x, 0, self.width() - x - room_after, self.height()),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self._label,
        )
        return tint


class _IconTextButton(_WithLabel):
    """An icon button with a text label beside it, for a control whose
    label names what the next click does (Pause, then "Resume · 0:12").
    """

    def _relayout(self) -> None:
        metric = tokens.FlowMetric
        width = QFontMetricsF(flow_font(12, 500)).horizontalAdvance(self._label)
        self.setFixedWidth(round(metric.PAD + metric.ICON + 6 + width + metric.PAD))
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_labelled(painter, flow_font(12, 500), tokens.FlowMetric.PAD)
        painter.end()


class _TextButton(_IconButton):
    """A bare word. Cancel, where a cross would read as "close the bar"
    rather than "do not record this".
    """

    def __init__(self, label: str, parent: QWidget | None = None):
        self._label = label
        super().__init__("close", parent)
        width = QFontMetricsF(flow_font(12, 500)).horizontalAdvance(label)
        self.setFixedWidth(round(width + tokens.FlowMetric.PAD * 2 + 8))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._active:
            self._paint_wash(painter, "TOOL_ACTIVE_BG")
        elif self._hovered and self._enabled:
            self._paint_wash(painter, "ROW_HOVER_BG")
        painter.setFont(flow_font(12, 500))
        if not self._enabled:
            token = "TOOL_DISABLED_FG"
        else:
            token = "TOOL_ACTIVE_FG" if self._active else "TOOL_IDLE_FG"
        painter.setPen(design.flow_color(token))
        painter.drawText(
            self.rect(), int(Qt.AlignmentFlag.AlignCenter), self._label
        )
        painter.end()
