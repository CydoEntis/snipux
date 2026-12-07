"""What a click would take, while Window mode or Full screen is picking.

Accent rather than the selection's white, because nothing has been chosen
yet.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QFont, QFontMetricsF, QPainter, QPen

from snipux import design
from snipux.overlay.part import OverlayPart


class PickPainter(OverlayPart):
    # How far inside a monitor's usable corner its size chip sits.
    _MONITOR_CHIP_MARGIN = 16

    def paint(self, painter: QPainter) -> None:
        window = self.window
        if window.picking.window_armed and window.picking.hovered_window is not None:
            self._paint_window(painter, *window.picking.hovered_window)
        if window.picking.monitor_armed and window.picking.hovered_monitor is not None:
            self._paint_monitor(painter, window.picking.hovered_monitor)

    def _paint_window(self, painter: QPainter, title: str, absolute: QRectF) -> None:
        """Named, because two same-sized windows look identical outlined,
        and picking the wrong one only shows up afterwards."""
        rect = self.window.desk.to_local_rect(absolute)
        _paint_highlight(painter, fill=rect, outline=rect)
        origin = QPointF(rect.left(), rect.top() - design.tokens.Metric.CHIP_OFFSET_Y)
        _paint_chip(painter, title, absolute.size(), origin)

    def _paint_monitor(self, painter: QPainter, monitor: QRectF) -> None:
        """All of it on the monitor it names. The outline is inside the edge,
        which is a bezel: half of one straddling it would land on the
        neighbour. The chip is inside the usable corner: above the rect is
        the monitor above, or a gap no monitor shows.
        """
        desk = self.window.desk
        rect = desk.to_local_rect(monitor)
        _paint_highlight(painter, fill=rect, outline=rect.adjusted(1, 1, -1, -1))
        margin = self._MONITOR_CHIP_MARGIN
        usable = desk.to_local_rect(desk.usable_area(monitor))
        _paint_chip(painter, "", monitor.size(), usable.topLeft() + QPointF(margin, margin))


def _paint_highlight(painter: QPainter, *, fill: QRectF, outline: QRectF) -> None:
    painter.setBrush(design.flow_color("WINDOW_HOVER_FILL"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRect(fill)

    pen = QPen(design.flow_color("WINDOW_HOVER"))
    pen.setWidth(2)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(outline)


def _paint_chip(painter: QPainter, title: str, size: QSizeF, origin: QPointF) -> None:
    """`title` and the target's own `size`, at `origin` (window-local)."""
    dimensions = f"{round(size.width())} × {round(size.height())}"
    label = f"{title} — {dimensions}" if title else dimensions
    font = QFont(design.font_families().ui)
    font.setPixelSize(12)
    font.setWeight(QFont.Weight(600))
    width = QFontMetricsF(font).horizontalAdvance(label) + 20
    chip = QRectF(origin.x(), origin.y(), width, 22)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(design.flow_color("ACCENT"))
    painter.drawRoundedRect(chip, 6, 6)
    painter.setFont(font)
    painter.setPen(design.flow_color("ACCENT_FG"))
    painter.drawText(chip, int(Qt.AlignmentFlag.AlignCenter), label)
