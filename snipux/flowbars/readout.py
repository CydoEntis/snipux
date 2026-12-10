"""A bar's mono text: a count, a size."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QWidget

from snipux import design

from .painting import flow_font


class _Readout(QLabel):
    """A mono readout."""

    def __init__(self, parent: QWidget | None = None, *, token: str = "ROW_IDLE_FG"):
        super().__init__(parent)
        self._token = token
        self.setFont(flow_font(12.5, 600, mono=True))
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._apply()

    def set_token(self, token: str) -> None:
        self._token = token
        self._apply()

    def _apply(self) -> None:
        self.setStyleSheet(f"color: {design.flow_color(self._token).name()};")
