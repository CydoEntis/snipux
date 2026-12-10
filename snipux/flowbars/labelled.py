"""The controls of a bar that carry words: what they are set to, or what the
next click does."""

from __future__ import annotations

import math

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter
from PySide6.QtWidgets import QWidget

from snipux import design
from snipux.design import tokens

from .buttons import _IconButton
from .painting import flow_font, paint_notch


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


class _LabelledIcon(_WithLabel):
    """An icon button that also says what it is set to, with a chevron.

    Used where the answer matters more than the control: which destination
    a recording is headed for is the one thing on the ready bar a glyph
    alone would leave the user guessing at, so it is named.
    """

    def label(self) -> str:
        return self._label

    def _relayout(self) -> None:
        metric = tokens.FlowMetric
        width = QFontMetricsF(flow_font(*tokens.BarFont.CHIP)).horizontalAdvance(self._label)
        self.setFixedWidth(
            math.ceil(metric.PAD + metric.ICON + 6 + width + 5 + metric.CHEVRON + metric.PAD)
        )
        self.update()

    def paintEvent(self, event) -> None:
        metric = tokens.FlowMetric
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        tint = self._paint_labelled(
            painter, flow_font(*tokens.BarFont.CHIP), metric.CHEVRON + metric.PAD
        )
        design.icon("chevron", tint).paint(
            painter,
            self.width() - metric.PAD - metric.CHEVRON,
            (self.height() - metric.CHEVRON) // 2,
            metric.CHEVRON,
            metric.CHEVRON,
        )
        painter.end()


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


class _DelayButton(_IconButton):
    """The timer, carrying its value once one is set -- the chooser's delay
    flag, on this bar.

    It used to be the bare glyph whatever was set, so a 10s countdown
    carried over from the chooser was invisible until Record was pressed and
    nothing happened for ten seconds. A countdown is the one thing here that
    can surprise you, so it earns width exactly when it is armed.
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__("timer", parent)
        self._value = ""
        self.set_value("")

    def value(self) -> str:
        return self._value

    def set_value(self, value: str) -> None:
        metric = tokens.BarMetric
        self._value = value
        width = metric.BTN
        if value:
            metrics = QFontMetricsF(flow_font(*tokens.BarFont.DELAY, mono=True))
            width = round(
                2 * metric.FLAG_PAD_H + tokens.FlowMetric.ICON + metric.FLAG_GAP
                + metrics.horizontalAdvance(value)
            )
        self.setFixedWidth(width)
        self.update()

    def paintEvent(self, event) -> None:
        if not self._value:
            super().paintEvent(event)
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_armed(painter)
        if self._notch:
            paint_notch(painter, self.width(), self.height(), enabled=self._enabled)
        painter.end()

    def _paint_armed(self, painter: QPainter) -> None:
        metric = tokens.FlowMetric
        wash = design.flow_color("ACCENT_WASH")
        if self._hovered and self._enabled:
            wash = wash.lighter(125)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(wash)
        painter.drawRoundedRect(QRectF(self.rect()), metric.BTN_RADIUS, metric.BTN_RADIUS)

        foreground = design.flow_color("ACCENT_SOFT")
        x = tokens.BarMetric.FLAG_PAD_H
        size = metric.ICON
        design.icon(self._icon_name, foreground).paint(
            painter, x, round((self.height() - size) / 2), size, size
        )
        x += size + tokens.BarMetric.FLAG_GAP
        painter.setFont(flow_font(*tokens.BarFont.DELAY, mono=True))
        painter.setPen(foreground)
        painter.drawText(
            QRectF(x, 0, self.width() - x, self.height()),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self._value,
        )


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
        if self._hovered and self._enabled:
            self._paint_wash(painter, "ROW_HOVER_BG")
        painter.setFont(flow_font(12, 500))
        painter.setPen(design.flow_color(
            "TOOL_IDLE_FG" if self._enabled else "TOOL_DISABLED_FG"
        ))
        painter.drawText(
            self.rect(), int(Qt.AlignmentFlag.AlignCenter), self._label
        )
        painter.end()
