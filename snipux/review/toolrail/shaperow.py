"""The Shape tool's row: which shape, and how it is drawn."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QWidget

from ...i18n import tr
from . import panel, spec

_FILLS = (("outline", tr("Outline")), ("filled", tr("Filled")), ("both", tr("Tint")))
_HEADS = ((False, tr("One head")), (True, tr("Both heads")))


class _StyleButton(panel.IconButton):
    """A fill or an arrow's heads, drawn rather than an icon of its own."""

    def __init__(self, value, tooltip: str):
        super().__init__("rect", tooltip, side=28)
        self.value = value
        self.on_colour, self.on_background = panel.TEXT, panel.PRESSED_CSS

    def _dress(self) -> None:
        panel.style_button(self, self.on_background if self.is_on else "transparent", radius=7)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colour = QColor(panel.TEXT if self.is_on else "#9a9ea6")
        if isinstance(self.value, bool):
            self._paint_heads(painter, colour)
        else:
            self._paint_fill(painter, colour)
        painter.end()

    def _paint_fill(self, painter: QPainter, colour: QColor) -> None:
        box = QRectF(self.rect()).adjusted(7.5, 7.5, -7.5, -7.5)
        tint = QColor(colour)
        tint.setAlphaF({"outline": 0.0, "filled": 1.0, "both": 0.3}[self.value])
        painter.setBrush(tint)
        painter.setPen(QPen(colour, 1.5))
        painter.drawRoundedRect(box, 3, 3)

    def _paint_heads(self, painter: QPainter, colour: QColor) -> None:
        middle = self.height() / 2
        left, right = 5.0, self.width() - 5.0
        painter.setPen(QPen(colour, 1.8))
        painter.drawLine(QPointF(left + 2, middle), QPointF(right - 2, middle))
        tips = [(right, -1)] + ([(left, 1)] if self.value else [])
        for tip, back in tips:
            head = QPainterPath(QPointF(tip, middle))
            head.lineTo(tip + back * 6, middle - 4)
            head.lineTo(tip + back * 6, middle + 4)
            head.closeSubpath()
            painter.fillPath(head, colour)


class ShapeRow(QWidget):
    shapePicked = Signal(str)
    fillPicked = Signal(str)
    headsPicked = Signal(bool)

    def __init__(self):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        self.shapes: dict[str, panel.IconButton] = {}
        for shape in spec.SHAPES:
            button = panel.IconButton(shape, spec.NAMES[shape], side=28, glyph=15)
            button.on_colour, button.on_background = panel.TEXT, panel.PRESSED_CSS
            button.clicked.connect(lambda _=False, s=shape: self.shapePicked.emit(s))
            self.shapes[shape] = button
            row.addWidget(button)
        row.addStretch(1)
        self.fills = self._styles(row, _FILLS, self.fillPicked)
        self.heads = self._styles(row, _HEADS, self.headsPicked)

    def _styles(self, row: QHBoxLayout, choices, signal) -> dict:
        made = {}
        for value, label in choices:
            button = _StyleButton(value, label)
            button.clicked.connect(lambda _=False, v=value: signal.emit(v))
            made[value] = button
            row.addWidget(button)
        return made

    def show_choices(self, shape: str, fill: str, both_heads: bool) -> None:
        for name, button in self.shapes.items():
            button.set_on(name == shape)
        for value, button in self.fills.items():
            button.setVisible(shape in ("rect", "ellipse"))
            button.set_on(value == fill)
        for value, button in self.heads.items():
            button.setVisible(shape == "arrow")
            button.set_on(value == both_heads)
