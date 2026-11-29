"""The mode menu."""

from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QKeySequence, QPainter
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from snipux import design, glass
from snipux.design import tokens

from .menurow import _MenuRow, _MenuRule
from .modes import RowSpec


class _Menu(QWidget):
    """The mode menu: a frameless top-level `Qt.Popup`, never a child
    widget of the row.

    Top-level because an open menu has to paint over the hint pill beneath
    the row, which a child of the row cannot do; and a popup closes itself
    on a click anywhere else, which is the dismissal the handoff asks for.
    """

    picked = pyqtSignal(str)
    closed = pyqtSignal()

    def __init__(self, rows, last_region: RowSpec, selected: str, parent=None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        metric = tokens.BarMetric
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        # Its own window, but still the row's child, which is how its glass
        # finds the overlay behind it.
        self.glass = glass.Glass(self)
        column = QVBoxLayout(self)
        column.setContentsMargins(
            metric.MENU_PAD, metric.MENU_PAD, metric.MENU_PAD, metric.MENU_PAD
        )
        column.setSpacing(0)
        self._rows: dict[str, _MenuRow] = {}
        for spec in rows:
            self._add(column, spec, selected)
        self.rule = _MenuRule(self)
        column.addWidget(self.rule)
        self._add(column, last_region, selected)
        self.setFixedWidth(metric.MENU_W_MODE)
        self.adjustSize()

    def _add(self, column: QVBoxLayout, spec: RowSpec, selected: str) -> None:
        row = _MenuRow(spec, spec.value == selected, self)
        row.clicked.connect(self.picked)
        self._rows[spec.value] = row
        column.addWidget(row)

    def keyPressEvent(self, event) -> None:
        """Pick the row whose shortcut was pressed.

        A popup holds the keyboard for as long as it is open, so while this
        is up the overlay's own `keyPressEvent` -- and through it the
        chooser's `handle_key` -- never runs. Every row in this menu prints
        its shortcut down the right-hand side, so the keys were advertised
        and then did nothing: reported as "cant do it from when this is
        open", with a screenshot of R, W, F, A and B sitting there.

        Matched against the rows' own `spec.shortcut` rather than a second
        table of letters, so what is drawn and what works cannot disagree. A
        disabled row ignores its key exactly as it ignores its click.
        """
        pressed = QKeySequence(
            event.keyCombination() if hasattr(event, "keyCombination")
            else event.key() | event.modifiers().value
        ).toString()
        row = self._row_for(pressed)
        if row is not None:
            if not row.spec.disabled:
                self.picked.emit(row.value)
            event.accept()
            return
        # Escape and anything else stay Qt's: a popup already closes itself
        # on Escape, and swallowing the rest would make this menu the only
        # thing in the app that eats keys it has no use for.
        super().keyPressEvent(event)

    def _row_for(self, pressed: str) -> _MenuRow | None:
        for row in self._rows.values():
            shortcut = row.spec.shortcut
            if shortcut and QKeySequence(shortcut).toString().lower() == pressed.lower():
                return row
        return None

    def closeEvent(self, event) -> None:
        self.closed.emit()
        super().closeEvent(event)

    def paintEvent(self, event) -> None:
        metric = tokens.BarMetric
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = glass.rounded(rect, metric.MENU_RADIUS)
        self.glass.paint(painter, path, design.bar_color("MENU_BG"))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(design.bar_color("MENU_BORDER"))
        painter.drawPath(path)
        painter.end()
