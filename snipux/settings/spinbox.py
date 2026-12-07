"""A number field in this window's styling."""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QSpinBox, QWidget

from .. import design
from ..design import tokens
from ..winchrome import ui_font

_STEP_W = 22


def _spin_style() -> str:
    """The number field, in the text field's colours. Unstyled it took the
    desktop's: black digits on this window's near-black on a light theme."""
    win, metric = tokens.Win, tokens.WinMetric
    return (
        f"QSpinBox {{ background: {win.FIELD_BG}; color: {win.TEXT_PRIMARY};"
        f" border: 1px solid {win.FIELD_BORDER};"
        f" border-radius: {metric.CONTROL_RADIUS}px; padding: 0 0 0 11px; }}"
        f"QSpinBox:hover, QSpinBox:focus {{ border-color: {win.CONTROL_BORDER_HOVER}; }}"
        f"QSpinBox::up-button, QSpinBox::down-button {{ border: none;"
        f" background: transparent; width: {_STEP_W}px; }}"
        "QSpinBox::up-arrow, QSpinBox::down-arrow { image: none; width: 0; height: 0; }"
    )


class SpinBox(QSpinBox):
    """A number field whose two steps are this window's own chevrons: the
    platform draws its arrows in a palette colour the stylesheet above
    leaves black on black."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(tokens.WinMetric.CONTROL_H)
        self.setFont(ui_font(12.5, 500))
        self.setStyleSheet(_spin_style())

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        size = 10
        pixmap = design.icon("chevron", tokens.Win.ICON_IDLE).pixmap(
            QSize(size, size), self.devicePixelRatioF()
        )
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        x = self.width() - _STEP_W + (_STEP_W - size) // 2 - 1
        middle = self.height() / 2
        painter.drawPixmap(x, round(middle + 2), pixmap)
        painter.translate(x, middle - 2)
        painter.scale(1, -1)
        painter.drawPixmap(0, 0, pixmap)
        painter.end()
