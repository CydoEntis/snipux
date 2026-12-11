"""The overlay's toast: a line under the selection saying what just happened,
sometimes with the way to take it back.

`overlaychrome.Toast`, which the editor shows along its own bottom edge, in
the bars' look and placed by the selection.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QPushButton

from snipux.overlaychrome import Toast
from snipux.rail import shadow, style

_RADIUS = 10
_PAD_H, _PAD_V = 14, 8


class OverlayToast(Toast):
    actionClicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.layout().setContentsMargins(_PAD_H, _PAD_V, _PAD_H, _PAD_V)
        self._icon_label.hide()
        self._text_label.setFont(style.font(13, 400))
        self._text_label.setStyleSheet(f"color: {style.colour('text').name()};")
        self.action = QPushButton(self)
        self.action.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.action.setFont(style.font(13, 600))
        self.action.setStyleSheet(
            "QPushButton { border: none; background: transparent; padding: 0;"
            f" color: {style.colour('accent').name()}; }}"
        )
        self.action.clicked.connect(self._on_action)
        self.action.hide()
        self.layout().addWidget(self.action)
        self._timer.setInterval(style.Metric.TOAST_MS)
        shadow.cast(self, _RADIUS)

    def show_message(
        self, icon_name: str, text: str, bounds: QRectF,
        *, selection: QRectF | None = None, action: str = "",
    ) -> None:
        """`bounds` is the usable area of the selection's monitor, and both
        rects are window-local."""
        super().show_message(icon_name, f"{text} ·" if action else text, bounds)
        self.action.setText(action)
        self.action.setVisible(bool(action))
        self.layout().invalidate()
        self.layout().activate()
        size = self.sizeHint()
        centre = (selection or bounds).center().x()
        left = min(centre - size.width() / 2, bounds.right() - 8 - size.width())
        self.setGeometry(
            round(max(bounds.left() + 8, left)),
            round(_top(bounds, selection, size.height())),
            size.width(), size.height(),
        )

    def _on_action(self) -> None:
        self.hide()
        self.actionClicked.emit()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(style.colour("toast"))
        painter.setPen(QPen(style.colour("menu_ring"), 1))
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), _RADIUS, _RADIUS
        )
        painter.end()

    def mousePressEvent(self, event) -> None:
        event.accept()


def _top(bounds: QRectF, selection: QRectF | None, height: int) -> float:
    """80px under the selection; inside its bottom edge where there is no
    room, and near the bottom of the monitor with nothing selected."""
    below = style.Metric.TOAST_BELOW
    if selection is None:
        return bounds.bottom() - below - height
    top = selection.bottom() + below
    if top + height > bounds.bottom() - 8:
        top = min(selection.bottom(), bounds.bottom()) - below - height
    return max(bounds.top() + 8, top)
