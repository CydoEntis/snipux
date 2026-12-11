"""The tab the top bar folds to once a region exists.

Holds the mode so it stays in view while the rail works on the region;
clicking it, or Space, opens the full bar again.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLabel

from snipux.i18n import tr
from snipux.rail import Surface, style


class ChooserTab(Surface):
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._label = QLabel(self)
        self._label.setFont(style.font(12))
        self.add(self._label)
        self.setToolTip(tr("Open the capture bar"))
        self.hide()

    def set_text(self, text: str) -> None:
        self._label.setText(text)
        self.adjustSize()

    def mouseReleaseEvent(self, event) -> None:
        event.accept()
        if self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
