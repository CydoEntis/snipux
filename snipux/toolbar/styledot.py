"""The style slot: one button that is its own preview."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from snipux import design
from snipux.i18n import tr
from snipux.marks import ToolStyle

from .tools import _tool_label


class _StyleDot(QWidget):
    """The style slot: one button that is its own preview -- a dot in the
    active tool's colour at its stroke's diameter, or a ring in that colour
    for a shape that is outline only -- so colour, stroke and fill read
    without opening anything. A redaction has no colour, so its dot is the
    bar's own idle grey, at its strength.

    It opens the style popover. A tool nothing on it can change
    (`tokens.UNSTYLED_TOOLS`) dims it and it stops opening, because a
    control that can do nothing should not look live. That dim is real
    opacity -- one of the two places the handoff allows it -- painted here
    rather than put on the widget as an effect.
    """

    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        metric = design.tokens.BarMetric
        self.setFixedSize(metric.BTN, metric.BTN)
        self.setMouseTracking(True)
        self._style = ToolStyle(
            colour=design.tokens.INK_SWATCHES[0][1], size=design.tokens.Metric.STROKE_DEFAULT
        )
        self._tool: str | None = None
        self._open = False
        self._refresh()

    @property
    def is_stylable(self) -> bool:
        return self._tool is not None and self._tool not in design.tokens.UNSTYLED_TOOLS

    @property
    def is_open(self) -> bool:
        return self._open

    @property
    def style(self) -> ToolStyle:
        return self._style

    def _sections(self) -> list[str]:
        return design.tokens.STYLE_SECTIONS.get(self._tool, [])

    @property
    def is_ring(self) -> bool:
        """Outline only: the fill is part of what the dot has to show."""
        return "fill" in self._sections() and self._style.fill == "outline"

    @property
    def diameter(self) -> float:
        metric = design.tokens.BarMetric
        scale = (
            metric.STYLE_DOT_SCALE_HIGHLIGHTER
            if self._tool == "highlighter"
            else metric.STYLE_DOT_SCALE
        )
        value = self._style.strength if "strength" in self._sections() else self._style.size
        return max(metric.STYLE_DOT_MIN, min(value * scale, metric.STYLE_DOT_MAX))

    def set_style(self, style: ToolStyle) -> None:
        self._style = style
        self._refresh()

    def set_tool(self, tool: str | None) -> None:
        self._tool = tool
        self._refresh()

    def set_open(self, open_: bool) -> None:
        self._open = open_
        self.update()

    def _refresh(self) -> None:
        tool = self._tool
        name = design.tokens.TOOL_NAMES.get(tool, _tool_label(tool)) if tool else ""
        if tool is None:
            tooltip = tr("Style — pick a tool first")
        elif not self.is_stylable:
            tooltip = tr("{tool} has nothing to style", tool=name)
        elif "strength" in self._sections():
            tooltip = tr(
                "{tool} · strength {strength} — click for style",
                tool=name, strength=self._style.strength,
            )
        else:
            colour = QColor(self._style.colour).name()
            tooltip = tr(
                "{tool} · {colour} · {size}px — click for style",
                tool=name, colour=colour, size=self._style.size,
            )
        self.setToolTip(tooltip)
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if self.is_stylable else Qt.CursorShape.ArrowCursor
        )
        self.update()

    def mousePressEvent(self, event) -> None:
        # Accepted even when it will not open: the frame under the bar reads
        # an unhandled press as the start of a drag.
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.is_stylable
            and self.rect().contains(event.position().toPoint())
        ):
            self.clicked.emit()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        metric = design.tokens.BarMetric
        if not self.is_stylable:
            painter.setOpacity(design.tokens.BarColor.DISABLED_OPACITY)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(design.bar_color("STYLE_DOT_BG_OPEN" if self._open else "STYLE_DOT_BG"))
        painter.drawRoundedRect(QRectF(self.rect()), metric.BTN_RADIUS, metric.BTN_RADIUS)
        colour = (
            design.bar_color("TOOL_IDLE_FG")
            if "strength" in self._sections()
            else QColor(self._style.colour)
        )
        if self.is_ring:
            self._paint_ring(painter, colour)
        else:
            self._paint_dot(painter, colour)
        painter.end()

    def _paint_ring(self, painter: QPainter, colour: QColor) -> None:
        # The spec's inset ring: drawn inside the diameter, so an outline
        # and a filled shape at the same stroke read the same size.
        width = design.tokens.BarMetric.STYLE_DOT_OUTLINE
        radius = self.diameter / 2 - width / 2
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(colour, width))
        painter.drawEllipse(QRectF(self.rect()).center(), radius, radius)

    def _paint_dot(self, painter: QPainter, colour: QColor) -> None:
        centre = QRectF(self.rect()).center()
        radius = self.diameter / 2
        # The ring sits outside the dot, so a dot in a colour close to the
        # bar's own still has an edge.
        ring = radius + design.tokens.BarMetric.STYLE_DOT_RING
        painter.setBrush(design.bar_color("STYLE_DOT_RING"))
        painter.drawEllipse(centre, ring, ring)
        painter.setBrush(colour)
        painter.drawEllipse(centre, radius, radius)
