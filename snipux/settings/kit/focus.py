"""A focus ring for the keyboard only: one left behind by every click says
nothing."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen

from . import palette

# The window losing and regaining focus, or a menu closing, is not the user
# moving to this widget some new way.
_UNCHANGED = (Qt.FocusReason.ActiveWindowFocusReason, Qt.FocusReason.PopupFocusReason)


class KeyboardFocus:
    """Mixed in before the widget class. Painted widgets read
    `keyboard_focus`; stylesheet ones are matched on the `ring` property."""

    keyboard_focus = False

    def focusInEvent(self, event) -> None:
        if event.reason() not in _UNCHANGED:
            self._set_ring(event.reason() != Qt.FocusReason.MouseFocusReason)
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        if event.reason() not in _UNCHANGED:
            self._set_ring(False)
        super().focusOutEvent(event)

    def _set_ring(self, shown: bool) -> None:
        if shown == self.keyboard_focus:
            return
        self.keyboard_focus = shown
        self.setProperty("ring", shown)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()


def paint_ring(painter: QPainter, rect: QRectF, radius: float) -> None:
    """The 2px accent outline, drawn just inside `rect`."""
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(palette.accent()), 2))
    painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), radius, radius)
