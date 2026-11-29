"""A dropdown in this window's styling."""

from __future__ import annotations

from PyQt6.QtCore import QPoint, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QMenu, QPushButton, QWidget

from .. import design
from ..design import tokens
from ..winchrome import _ui_font
from .style import CONTROL_W, dropdown_style, menu_style, paint_chevron


class Select(QPushButton):
    """A dropdown in this window's own styling: the choice's glyph and name
    on a field, a chevron at the end, and a menu of every option.

    Not a `QComboBox`: its arrow and its popup list come from the platform
    style, which draws a light system list under a dark window.

    `options` are `(value, label, glyph or None)`. `changed` fires on a
    pick that changes the value, never on `set_value`.
    """

    changed = pyqtSignal(str)

    def __init__(self, options, current: str, parent: QWidget | None = None):
        super().__init__(parent)
        self._options = list(options)
        values = [value for value, _label, _glyph in self._options]
        self._value = current if current in values else values[0]
        self._menu: QMenu | None = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(_ui_font(12.5, 500))
        self.setFixedSize(CONTROL_W, tokens.WinMetric.CONTROL_H)
        self.setIconSize(QSize(15, 15))
        self.setStyleSheet(dropdown_style(10))
        self.clicked.connect(self._open)
        self._refresh()

    def value(self) -> str:
        return self._value

    def values(self) -> list[str]:
        return [value for value, _label, _glyph in self._options]

    def set_value(self, value: str) -> None:
        if value in self.values():
            self._value = value
            self._refresh()

    def menu_widget(self) -> QMenu | None:
        """The menu the last click opened, or None before one has."""
        return self._menu

    def _refresh(self) -> None:
        label, glyph = next(
            (label, glyph) for value, label, glyph in self._options if value == self._value
        )
        self.setText(label)
        self.setAccessibleDescription(label)
        self.setIcon(design.icon(glyph, tokens.Win.TEXT_SECONDARY) if glyph else QIcon())

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        paint_chevron(self)

    def _open(self) -> None:
        win = tokens.Win
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        menu.setStyleSheet(menu_style())
        menu.setFont(_ui_font(12.5, 500))
        menu.setMinimumWidth(self.width())
        for value, label, glyph in self._options:
            action = menu.addAction(label)
            current = value == self._value
            if glyph:
                action.setIcon(design.icon(glyph, win.ICON_ACTIVE if current else win.ICON_IDLE))
            if current:
                # The current choice is the bold one: a tick column would
                # push every label right for the sake of one row.
                font = _ui_font(12.5, 600)
                action.setFont(font)
            action.triggered.connect(lambda _checked=False, v=value: self._choose(v))
        self._menu = menu
        menu.popup(self.mapToGlobal(QPoint(0, self.height() + 4)))

    def _choose(self, value: str) -> None:
        if value == self._value:
            return
        self._value = value
        self._refresh()
        self.changed.emit(value)
