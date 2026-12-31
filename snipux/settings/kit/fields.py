"""A line of text, a dropdown and a slider."""

from __future__ import annotations

from typing import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QSlider, QWidget

from ... import design
from ...winchrome import mono_font, ui_font
from . import palette
from .focus import KeyboardFocus, paint_ring


class TextField(QLineEdit):
    """`changed` is the user typing; `set_value` says nothing. Save it with
    `Page.save_later`, so a word is not written a letter at a time."""

    changed = Signal(str)

    def __init__(
        self, text: str = "", *, mono: bool = False, placeholder: str = "", name: str = ""
    ):
        super().__init__(text)
        self.setProperty("kit", "field")
        self.setFont(mono_font(13) if mono else ui_font(13, 400))
        self.setFixedHeight(palette.FIELD_H)
        self.setPlaceholderText(placeholder)
        self.setAccessibleName(name or placeholder)
        self.textEdited.connect(self.changed)

    def value(self) -> str:
        return self.text()

    def set_value(self, text: str) -> None:
        self.setText(text)


class Dropdown(KeyboardFocus, QComboBox):
    """One choice of many. `options` are (value, text)."""

    changed = Signal(object)

    def __init__(self, options: Sequence[tuple], value, name: str = ""):
        super().__init__()
        self.setProperty("kit", "dropdown")
        self.setFont(ui_font(13, 400))
        self.setFixedHeight(palette.CONTROL_H)
        self.setMinimumWidth(160)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(name)
        self.offer(options, value)
        self.activated.connect(lambda _index: self.changed.emit(self.value()))

    def offer(self, options: Sequence[tuple], value) -> None:
        """These instead of what there was. Nothing has been `changed`."""
        self.clear()
        for option, text in options:
            self.addItem(text, option)
        self.set_value(value)

    def value(self):
        return self.currentData()

    def set_value(self, value) -> None:
        self.setCurrentIndex(self.findData(value))

    def wheelEvent(self, event) -> None:
        # Scrolling the page must not change a setting it passes over.
        event.ignore()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        design.icon("chevron", palette.TEXT_2).paint(
            painter, self.width() - 23, (self.height() - 12) // 2, 12, 12
        )
        painter.end()


class _Track(KeyboardFocus, QSlider):
    def __init__(self):
        super().__init__(Qt.Orientation.Horizontal)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(150, palette.CONTROL_H)

    def wheelEvent(self, event) -> None:
        event.ignore()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.keyboard_focus:
            paint_ring(painter, self.rect().toRectF(), 8)
        if not self.isEnabled():
            painter.setOpacity(palette.DISABLED_OPACITY)
        span = max(1, self.maximum() - self.minimum())
        left, width = 9, self.width() - 18
        x = left + width * (self.value() - self.minimum()) / span
        middle = self.height() / 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(palette.TOGGLE_OFF))
        painter.drawRoundedRect(left, int(middle - 2), width, 4, 2, 2)
        painter.setBrush(QColor(palette.accent()))
        painter.drawRoundedRect(left, int(middle - 2), int(x - left), 4, 2, 2)
        painter.drawEllipse(int(x - 7), int(middle - 7), 14, 14)
        painter.end()


class Slider(QWidget):
    """A track and its value in words. Dragging emits `changed` at every
    step, so save it with `Page.save_later` or `Page.apply_later`."""

    changed = Signal(int)

    def __init__(
        self, minimum: int, maximum: int, value: int, name: str = "", *, suffix: str = " px"
    ):
        super().__init__()
        self._suffix = suffix
        self.track = _Track()
        self.track.setRange(minimum, maximum)
        self.track.setAccessibleName(name)
        self.readout = QLabel()
        self.readout.setProperty("kit", "description")
        self.readout.setFont(mono_font(12))
        self.readout.setMinimumWidth(48)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        row.addWidget(self.track)
        row.addWidget(self.readout)
        self.set_value(value)
        self.track.valueChanged.connect(self._moved)

    def value(self) -> int:
        return self.track.value()

    def set_value(self, value: int) -> None:
        self.track.blockSignals(True)
        self.track.setValue(value)
        self.track.blockSignals(False)
        self._say()

    def _say(self) -> None:
        self.readout.setText(f"{self.track.value()}{self._suffix}")

    def _moved(self, value: int) -> None:
        self._say()
        self.changed.emit(value)
