"""The slider, with a preview before it and its value after."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSlider, QWidget

from ...winchrome import ui_font
from . import panel
from .preview import Preview
from .state import Size

_SLIDER_CSS = (
    "QSlider { background: transparent; }"
    "QSlider::groove:horizontal { height: 6px; border-radius: 3px; background: #4a4c52; }"
    f"QSlider::sub-page:horizontal {{ border-radius: 3px; background: {panel.ACCENT}; }}"
    f"QSlider::handle:horizontal {{ width: 14px; margin: -4px 0; border-radius: 7px;"
    f" background: {panel.ACCENT}; }}"
)


class _Slider(QSlider):
    def __init__(self):
        super().__init__(Qt.Orientation.Horizontal)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setStyleSheet(_SLIDER_CSS)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def wheelEvent(self, event) -> None:
        # One step a notch: Qt's own is three.
        turned = event.angleDelta().y()
        if turned:
            self.setValue(self.value() + (1 if turned > 0 else -1))
        event.accept()


def accent_slider() -> QSlider:
    """The slider every pop-up in the image editor has."""
    return _Slider()


class SizeRow(QWidget):
    valueChanged = Signal(int)

    def __init__(self):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        self.preview = Preview()
        self.slider = _Slider()
        self.slider.valueChanged.connect(self.valueChanged)
        self.readout = QLabel()
        self.readout.setFont(ui_font(12, 400))
        self.readout.setStyleSheet(f"color: {panel.MUTED}; background: transparent;")
        self.readout.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.readout.setFixedWidth(32)
        row.addWidget(self.preview)
        row.addWidget(self.slider, 1)
        row.addWidget(self.readout)

    def show_size(self, size: Size, value: int, colour: str | None) -> None:
        # Quietly: this is the row catching up, not the user moving it.
        blocked = self.slider.blockSignals(True)
        self.slider.setRange(size.low, size.high)
        self.slider.setValue(value)
        self.slider.blockSignals(blocked)
        self.slider.setToolTip(f"{size.label}  [ ]")
        self.slider.setAccessibleName(size.label)
        self.readout.setText(f"{value}%" if size.kind == "dim" else f"{value}px")
        self.preview.show_size(size.kind, value * size.drawn, colour)
