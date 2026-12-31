"""What the pointer rests on says what it is, as it did before the page drew
it: over a bar no taller than its buttons, a page has nowhere to say it."""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QToolTip, QWidget
from shiboken6 import Shiboken

from ..rail import tooltip

# As long as Qt waits.
_REST_MS = 700


class Tips(QObject):
    def __init__(self, parent: QObject):
        super().__init__(parent)
        self._on: QWidget | None = None
        self._rested = QTimer(self, singleShot=True, interval=_REST_MS)
        self._rested.timeout.connect(self._say)

    def point(self, widget, arrived: bool) -> None:
        if not isinstance(widget, QWidget) or not Shiboken.isValid(widget):
            return
        if hasattr(widget, "tip_text"):
            (tooltip.schedule if arrived else tooltip.hide)(widget)
        elif arrived:
            self._on = widget
            self._rested.start()
        else:
            self._rested.stop()
            QToolTip.hideText()

    def _say(self) -> None:
        if self._on is not None and Shiboken.isValid(self._on) and self._on.toolTip():
            QToolTip.showText(QCursor.pos(), self._on.toolTip(), self._on)
