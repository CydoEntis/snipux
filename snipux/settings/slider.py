"""A bounded number as a slider."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSlider, QWidget

from ..design import tokens
from ..winchrome import _mono_font
from .style import CONTROL_W


class SliderControl(QWidget):
    """A bounded number as a slider with its value beside it -- the style
    popover's own control for stroke and strength, in this window's
    styling."""

    changed = pyqtSignal(int)

    def __init__(self, value: int, bounds: tuple[int, int], suffix: str = "", parent=None):
        super().__init__(parent)
        win = tokens.Win
        self._suffix = suffix
        self.setFixedSize(CONTROL_W, tokens.WinMetric.CONTROL_H)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(*bounds)
        self.slider.setValue(value)
        self.slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self.slider.setStyleSheet(
            f"QSlider::groove:horizontal {{ height: 4px; background: {win.TOGGLE_OFF};"
            f" border-radius: 2px; }}"
            f"QSlider::sub-page:horizontal {{ background: {tokens.Color.ACCENT};"
            f" border-radius: 2px; }}"
            f"QSlider::handle:horizontal {{ background: {win.TEXT_PRIMARY}; width: 14px;"
            f" margin: -5px 0; border-radius: 7px; }}"
        )
        self.slider.valueChanged.connect(self._on_value)
        row.addWidget(self.slider, 1)
        self.readout = QLabel()
        self.readout.setFont(_mono_font(12))
        self.readout.setFixedWidth(40)
        self.readout.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.readout.setStyleSheet(f"color: {win.TEXT_SECONDARY};")
        row.addWidget(self.readout)
        self._show(value)

    def value(self) -> int:
        return self.slider.value()

    def set_value(self, value: int) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(value)
        self.slider.blockSignals(False)
        self._show(self.slider.value())

    def _show(self, value: int) -> None:
        self.readout.setText(f"{value}{self._suffix}")

    def _on_value(self, value: int) -> None:
        self._show(value)
        self.changed.emit(value)
