"""The bar in the tools' place while a crop is being set."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from ...i18n import tr
from ...toolbar import BarChrome
from ...winchrome import ui_font

_HEIGHT = 40
_BUTTON_H = 28
_SHAPES = ((None, tr("Free")), (16 / 9, "16:9"), (4 / 3, "4:3"), (1.0, "1:1"))
_QUIET = "background: transparent; color: #8b9099;"
_FILLED = "background: rgba(255, 255, 255, 0.08); color: #e6e7e9;"
_PICKED = "background: rgba(255, 255, 255, 0.12); color: #f4f4f5;"
_APPLY = "background: #b6e34d; color: #12160a;"


class CropBar(BarChrome):
    """Its buttons are what there is to connect to, and `aspectPicked`."""

    # Width over height, or None for any shape.
    aspectPicked = Signal(object)

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedHeight(_HEIGHT)
        row = QHBoxLayout(self)
        row.setContentsMargins(13, 0, 6, 0)
        row.setSpacing(4)
        row.addWidget(_label(tr("Crop"), "#f4f4f5", 600))
        row.addSpacing(6)
        self._build_shapes(row)
        row.addSpacing(10)
        self.size_label = _label("", "#c9cbd0", 400)
        row.addWidget(self.size_label)
        row.addSpacing(10)
        self.whole_button = _button(tr("Reset"), _QUIET, tr("Keep the whole picture"))
        self.cancel_button = _button(tr("Cancel"), _FILLED, "Esc")
        self.done_button = _button(f"{tr('Apply')} ⏎", _APPLY, "Enter")
        for button in (self.whole_button, self.cancel_button, self.done_button):
            row.addWidget(button)
        self.show_aspect(None)

    def _build_shapes(self, row: QHBoxLayout) -> None:
        self.shape_buttons: dict[float | None, QPushButton] = {}
        for aspect, name in _SHAPES:
            button = _button(name, _QUIET, "")
            button.clicked.connect(lambda checked=False, a=aspect: self._pick(a))
            self.shape_buttons[aspect] = button
            row.addWidget(button)

    def _pick(self, aspect: float | None) -> None:
        self.show_aspect(aspect)
        self.aspectPicked.emit(aspect)

    def show_aspect(self, aspect: float | None) -> None:
        self.aspect = aspect
        for shape, button in self.shape_buttons.items():
            _dress(button, _PICKED if shape == aspect else _QUIET)

    def show_size(self, kept: QSize, whole: QSize) -> None:
        self.size_label.setText(f"{kept.width()} × {kept.height()}")
        self.size_label.setToolTip(
            "" if kept == whole else tr(
                "{kept} of {whole}",
                kept=self.size_label.text(), whole=f"{whole.width()} × {whole.height()}",
            )
        )

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor("#1c1d21"))
        painter.setPen(QPen(QColor(255, 255, 255, 20), 1))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 13, 13)
        painter.end()


def _label(text: str, colour: str, weight: int) -> QLabel:
    label = QLabel(text)
    label.setFont(ui_font(12, weight))
    label.setStyleSheet(f"color: {colour}; background: transparent;")
    return label


def _button(text: str, look: str, tip: str) -> QPushButton:
    button = QPushButton(text)
    button.setFont(ui_font(12, 500))
    button.setFixedHeight(_BUTTON_H)
    # Enter and Escape are the window's.
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setToolTip(tip)
    _dress(button, look)
    return button


def _dress(button: QPushButton, look: str) -> None:
    button.setStyleSheet(
        f"QPushButton {{ {look} border: none; border-radius: 7px; padding: 0 10px; }}"
    )
