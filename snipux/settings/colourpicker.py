"""Picking a tool's colour, or none of its own."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QPushButton, QWidget

from ..design import tokens
from ..winchrome import ui_font
from .colourpopup import ColourPopup, paint_dot
from .style import CONTROL_W, dropdown_style, paint_chevron


def _swatch_name(colour: str) -> str:
    """The swatch's own name for `colour`, or the hex where it has none."""
    for name, hex_colour in tokens.SETTINGS_SWATCHES:
        if hex_colour == colour:
            return tokens.colour_name(name)
    return colour.upper()


class ColourPicker(QPushButton):
    """A colour, or no colour of its own (`inherit_label`, drawn with
    `inherit_colours`), on a field that opens `ColourPopup`.

    `changed` carries the new value -- a `#rrggbb`, or None -- on a pick
    that changes it, never on `set_value`.
    """

    changed = Signal(object)

    def __init__(
        self,
        current: str | None,
        inherit_label: str,
        inherit_colours,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._value = current
        self._inherit_label = inherit_label
        self._inherit_colours = list(inherit_colours)
        self._popup: ColourPopup | None = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(ui_font(12.5, 500))
        self.setFixedSize(CONTROL_W, tokens.WinMetric.CONTROL_H)
        self.setStyleSheet(dropdown_style(34))
        self.clicked.connect(self._open)
        self._refresh()

    def value(self) -> str | None:
        return self._value

    def set_value(self, value: str | None) -> None:
        self._value = value
        self._refresh()

    def set_inherit(self, label: str, colours) -> None:
        """What choosing no colour of its own means just now -- for a
        tool's colour, whatever the default ink above it is."""
        self._inherit_label = label
        self._inherit_colours = list(colours)
        self._refresh()

    def popup_widget(self) -> "ColourPopup | None":
        """The popup the last click opened, or None before one has."""
        return self._popup

    def _refresh(self) -> None:
        self.setText(self._inherit_label if self._value is None else _swatch_name(self._value))
        self.setAccessibleDescription(self.text())
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        colours = self._inherit_colours if self._value is None else [self._value]
        size = 14
        paint_dot(painter, QRectF(12, (self.height() - size) / 2, size, size), colours)
        painter.end()
        paint_chevron(self)

    def _open(self) -> None:
        popup = ColourPopup(self._value, self._inherit_label, self._inherit_colours)
        popup.chosen.connect(self._choose)
        popup.setFixedWidth(max(self.width(), popup.sizeHint().width()))
        popup.move(self.mapToGlobal(QPoint(0, self.height() + 4)))
        popup.show()
        self._popup = popup

    def _choose(self, colour: str | None) -> None:
        if colour == self._value:
            return
        self._value = colour
        self._refresh()
        self.changed.emit(colour)
