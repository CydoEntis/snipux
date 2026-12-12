"""The Stamp tool's row: which stamp it puts down."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QGridLayout, QWidget

from ... import shapes
from ...design import tokens
from . import panel

_COLUMNS = 5


class _Cell(panel.IconButton):
    def __init__(self, kind: str, label: str):
        super().__init__("stamp", label, side=40)
        self.kind = kind
        self.colour = QColor(panel.TEXT)
        self.on_background = panel.PRESSED_CSS

    def _dress(self) -> None:
        panel.style_button(self, self.on_background if self.is_on else "transparent", radius=7)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(6, 6, -6, -6)
        shapes.Stamp(
            colour=self.colour, stroke_width=1, start=box.topLeft(),
            end=box.bottomRight(), kind=self.kind,
        ).draw(painter)
        painter.end()


class StampRow(QWidget):
    stampPicked = Signal(str)

    def __init__(self):
        super().__init__()
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)
        self.cells: dict[str, _Cell] = {}
        stamps = tokens.STAMP_SYMBOLS + tokens.STAMP_BADGES
        for index, (kind, label) in enumerate(stamps):
            cell = _Cell(kind, label)
            cell.clicked.connect(lambda _=False, k=kind: self.stampPicked.emit(k))
            self.cells[kind] = cell
            grid.addWidget(cell, *divmod(index, _COLUMNS))

    def show_choice(self, current: str, colour: str) -> None:
        for kind, cell in self.cells.items():
            cell.colour = QColor(colour)
            cell.set_on(kind == current)
            cell.update()
