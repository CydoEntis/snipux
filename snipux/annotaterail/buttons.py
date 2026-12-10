"""The rail's three buttons that are more than a glyph: the green finish
button with its arrow, the style dot and the watermark toggle."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QHBoxLayout, QWidget

from snipux import design
from snipux.i18n import tr
from snipux.marks import ToolStyle
from snipux.rail import RailButton, style

# A destination -> its glyph.
_FINISH_ICONS = {"Copy": "copy", "Save": "save", "Open": "edit"}


def finish_label(destination: str, copies_too: bool) -> str:
    if destination == "Save":
        return tr("Copy and save") if copies_too else tr("Save")
    return tr("Edit") if destination == "Open" else tr("Copy")


class PrimaryAction(QWidget):
    """The green button and the arrow beside it. The button does what Settings
    says a snip finishes with; the arrow lists the other ways."""

    activated = Signal(str)
    menuRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.button = RailButton("copy", tone="go", corners="left", parent=self)
        self.arrow = RailButton(
            tip=tr("Other ways to finish"), tone="go", chevron="up",
            width=style.Metric.COPY_ARROW_W, corners="right", parent=self,
        )
        self.button.clicked.connect(lambda: self.activated.emit(self.destination))
        self.arrow.clicked.connect(self.menuRequested)
        row.addWidget(self.button)
        row.addWidget(self.arrow)
        self.destination = "Copy"
        self.set_destination("Copy")

    def set_destination(self, destination: str, copies_too: bool = False) -> None:
        self.destination = destination
        self.button.set_icon(_FINISH_ICONS.get(destination, "copy"))
        self.button.set_tip(finish_label(destination, copies_too), "Enter")

    def paintEvent(self, event) -> None:
        pass

    def mousePressEvent(self, event) -> None:
        event.accept()


class StyleDot(RailButton):
    """The colour in hand, which opens the style popup."""

    def __init__(self, parent=None):
        super().__init__(tip=tr("Style"), menu=True, parent=parent)
        self.style = ToolStyle(colour=style.INK_COLOURS[0][0], size=design.tokens.Metric.STROKE_DEFAULT)

    def set_style(self, tool_style: ToolStyle) -> None:
        self.style = tool_style
        self.update()

    def paint_content(self, painter: QPainter, rect: QRectF, colour: QColor) -> None:
        centre = rect.center()
        painter.setPen(Qt.PenStyle.NoPen)
        ring = QColor(255, 255, 255, 89)
        for radius, fill in ((11, ring), (10, style.colour("bar")), (8, QColor(self.style.colour))):
            painter.setBrush(fill)
            painter.drawEllipse(centre, radius, radius)


class WatermarkButton(RailButton):
    """The watermark toggle. A press on its corner triangle, or a right
    click, opens its corner and opacity instead of switching it."""

    menuRequested = Signal()
    _CORNER = 13

    def __init__(self, parent=None):
        super().__init__(design.tokens.WATERMARK["glyph"], menu=True, parent=parent)
        self.unavailable_reason = ""
        self.rightClicked.connect(self.menuRequested)
        self._sync()

    def set_on(self, on: bool) -> None:
        super().set_on(on)
        self._sync()

    def set_unavailable_reason(self, reason: str) -> None:
        self.unavailable_reason = reason
        self.setEnabled(not reason)
        self._sync()

    def _sync(self) -> None:
        tokens = design.tokens
        on = self.is_on and not self.unavailable_reason
        self.icon_colour = style.colour("accent") if on else None
        tip = tokens.WATERMARK_TOOLTIP_ON if on else tokens.WATERMARK_TOOLTIP_OFF
        self.set_tip(self.unavailable_reason or tip)
        self.update()

    def mousePressEvent(self, event) -> None:
        corner = QPointF(self.width() - self._CORNER, self.height() - self._CORNER)
        pos = event.position()
        if (
            event.button() == Qt.MouseButton.LeftButton
            and pos.x() >= corner.x()
            and pos.y() >= corner.y()
        ):
            event.accept()
            self.menuRequested.emit()
            return
        super().mousePressEvent(event)
