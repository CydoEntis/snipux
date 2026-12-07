"""The stamp menu: what the stamp slot's notch opens.

A grid of the stamps themselves, each drawn by the very mark it puts down, in
the colour it will be put down in. The one under the slot's tick is the one a
click on the picture places next.
"""

from __future__ import annotations

from PyQt6.QtCore import QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QGridLayout, QPushButton

from snipux import design
from snipux.shapes import Stamp
from snipux.toolbar import BarChrome

from .surface import menu_geometry, paint_menu


class _StampCell(QPushButton):
    """One stamp in the grid: the stamp itself, on the selected fill when it
    is the one picked."""

    def __init__(self, kind: str, label: str, parent=None):
        super().__init__(parent)
        # Keys belong to the window the menu is over -- see CloseButton.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.kind = kind
        self.colour = QColor(design.tokens.DEFAULT_STYLE["stamp"]["color"])
        self._selected = False
        self._hovered = False
        self.setFlat(True)
        self.setStyleSheet("QPushButton { border: none; background: transparent; }")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(label)
        metric = design.tokens.BarMetric
        self.setFixedSize(metric.STAMP_CELL_W, metric.STAMP_CELL_H)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    @property
    def is_selected(self) -> bool:
        return self._selected

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def stamp(self) -> Stamp:
        """The stamp this cell shows, in the cell's own coordinates."""
        pad = design.tokens.BarMetric.STAMP_CELL_PAD
        box = QRectF(self.rect()).adjusted(pad, pad, -pad, -pad)
        return Stamp(
            colour=self.colour, stroke_width=1, start=box.topLeft(), end=box.bottomRight(),
            kind=self.kind,
        )

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._hovered or self._selected:
            radius = design.tokens.BarMetric.MENU_ROW_RADIUS
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(
                design.bar_color("ROW_HOVER_BG" if self._hovered else "ROW_SELECTED_BG")
            )
            painter.drawRoundedRect(QRectF(self.rect()), radius, radius)
        self.stamp().draw(painter)
        painter.end()


class StampMenu(BarChrome):
    """The stamp slot's menu: every stamp, the current one ticked, and a pick
    that reports which.

    A child of the window the bar sits over, for the reasons `FamilyMenu` is.
    """

    stampPicked = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        metric = design.tokens.BarMetric
        inset = metric.MENU_PAD + metric.BORDER
        layout = QGridLayout(self)
        layout.setContentsMargins(inset, inset, inset, inset)
        layout.setSpacing(metric.STAMP_GAP)
        self.cells: dict[str, _StampCell] = {}
        stamps = design.tokens.STAMP_SYMBOLS + design.tokens.STAMP_BADGES
        for index, (kind, label) in enumerate(stamps):
            cell = _StampCell(kind, label, self)
            cell.clicked.connect(lambda checked=False, k=kind: self._on_cell_clicked(k))
            self.cells[kind] = cell
            layout.addWidget(cell, *divmod(index, metric.STAMP_COLUMNS))
        self._current = design.tokens.STAMP_DEFAULT
        self.set_current(self._current)
        self.resize(self.sizeHint())

    @property
    def current(self) -> str:
        return self._current

    def set_current(self, kind: str) -> None:
        """Tick `kind` without reporting it, to seed the menu before it opens."""
        self._current = kind
        for name, cell in self.cells.items():
            cell.set_selected(name == kind)

    def set_colour(self, colour: str) -> None:
        """Draw every stamp in `colour`, a hex string: what the next one will be."""
        for cell in self.cells.values():
            cell.colour = QColor(colour)
            cell.update()

    def _on_cell_clicked(self, kind: str) -> None:
        self.set_current(kind)
        self.hide()
        self.stampPicked.emit(kind)

    def reposition(self, slot: QRect, bar: QRect, bounds: QRectF) -> None:
        """Where `FamilyMenu.reposition` puts a menu, from the stamp slot."""
        self.setGeometry(menu_geometry(self.sizeHint(), slot, bar, bounds))

    def paintEvent(self, event) -> None:
        paint_menu(self)

