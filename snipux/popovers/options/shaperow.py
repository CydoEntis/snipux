"""The shapes' row: which shape, and how it is drawn -- its fill, its line and
an arrow's heads."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QSpacerItem, QWidget

from ...design import tokens
from ...i18n import tr
from . import panel
from .state import PopupState

SHAPES = ("rect", "ellipse", "arrow", "line")
_FILLS = (("outline", tr("Outline")), ("filled", tr("Filled")), ("both", tr("Tint")))
_HEADS = ((False, tr("One head")), (True, tr("Both heads")))
_DASHES = tuple((name, label) for name, _pattern, label in tokens.DASH_CYCLE)
_GROUP_GAP = 10
_PATTERNS = {name: pattern for name, pattern, _label in tokens.DASH_CYCLE}


class _StyleButton(panel.IconButton):
    """A fill, a line or an arrow's heads, drawn rather than an icon of its
    own. `kind` is "fill", "dash" or "heads"."""

    def __init__(self, kind: str, value, tooltip: str):
        super().__init__("rect", tooltip, side=28)
        self.kind, self.value = kind, value
        self.on_colour, self.on_background = panel.TEXT, panel.PRESSED_CSS

    def _dress(self) -> None:
        panel.style_button(self, self.on_background if self.is_on else "transparent", radius=7)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colour = QColor(panel.TEXT if self.is_on else "#9a9ea6")
        {"fill": self._paint_fill, "dash": self._paint_dash, "heads": self._paint_heads}[
            self.kind
        ](painter, colour)
        painter.end()

    def _paint_fill(self, painter: QPainter, colour: QColor) -> None:
        box = QRectF(self.rect()).adjusted(7.5, 7.5, -7.5, -7.5)
        tint = QColor(colour)
        tint.setAlphaF({"outline": 0.0, "filled": 1.0, "both": 0.3}[self.value])
        painter.setBrush(tint)
        painter.setPen(QPen(colour, 1.5))
        painter.drawRoundedRect(box, 3, 3)

    def _paint_dash(self, painter: QPainter, colour: QColor) -> None:
        pen = QPen(colour, 2)
        pattern = _PATTERNS[self.value]
        if pattern:
            # Qt counts a pattern in pen widths.
            pen.setDashPattern([part / 2.5 for part in pattern])
        painter.setPen(pen)
        middle = self.height() / 2
        painter.drawLine(QPointF(6, middle), QPointF(self.width() - 6, middle))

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
    dashPicked = Signal(str)

    def __init__(self):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        self.shapes: dict[str, panel.IconButton] = {}
        for shape in SHAPES:
            button = panel.IconButton(shape, tokens.TOOL_NAMES[shape], side=28, glyph=15)
            button.on_colour, button.on_background = panel.TEXT, panel.PRESSED_CSS
            button.clicked.connect(lambda _=False, s=shape: self.shapePicked.emit(s))
            self.shapes[shape] = button
            row.addWidget(button)
        # Pushes the styles to the right of the shapes, and to the left when
        # there are no shapes to pick from.
        self._spacer = QSpacerItem(0, 0)
        row.addSpacerItem(self._spacer)
        self.fills = self._styles(row, "fill", _FILLS, self.fillPicked)
        self._gap = QSpacerItem(0, 0)
        row.addSpacerItem(self._gap)
        self.dashes = self._styles(row, "dash", _DASHES, self.dashPicked)
        self.heads = self._styles(row, "heads", _HEADS, self.headsPicked)

    def _styles(self, row: QHBoxLayout, kind: str, choices, signal) -> dict:
        made = {}
        for value, label in choices:
            button = _StyleButton(kind, value, label)
            button.clicked.connect(lambda _=False, v=value: signal.emit(v))
            made[value] = button
            row.addWidget(button)
        return made

    def show_choices(self, state: PopupState) -> None:
        for name, button in self.shapes.items():
            button.setVisible(name in state.shapes)
            button.set_on(name == state.tool)
        grows = QSizePolicy.Policy.Expanding if state.shapes else QSizePolicy.Policy.Fixed
        self._spacer.changeSize(0, 0, grows, QSizePolicy.Policy.Minimum)
        both = state.fill is not None and state.dash is not None
        self._gap.changeSize(_GROUP_GAP if both else 0, 0)
        self.layout().invalidate()
        for buttons, chosen in (
            (self.fills, state.fill), (self.dashes, state.dash), (self.heads, state.both_heads)
        ):
            for value, button in buttons.items():
                button.setVisible(chosen is not None)
                button.set_on(value == chosen)
