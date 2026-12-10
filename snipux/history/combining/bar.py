"""What is said of the picked ones, over the bottom of the recents."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Signal
from PySide6.QtGui import QMouseEvent, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ... import design
from ...i18n import ntr, tr
from ...winchrome import ui_font
from ..buttons import go_button, link_button, text_button
from ..metrics import PANEL, TEXT, TEXT_SOFT
from ..paint import panel


class PickedBar(QWidget):
    joining = Signal()
    comparing = Signal()
    cleared = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.count = 0
        icon = QLabel(self)
        icon.setPixmap(design.icon("join", TEXT).pixmap(16, 16))
        icon.setStyleSheet("background: transparent;")
        self._said = QLabel(self)
        self._said.setFont(ui_font(13.0, 400))
        self._said.setStyleSheet(f"color: {TEXT}; background: transparent;")
        self.compare_button = text_button(tr("Compare"), self)
        self.compare_button.setToolTip(tr("Box what changed from the older one to the newer"))
        self.compare_button.clicked.connect(self.comparing)
        self.join_button = go_button(tr("Join"), self)
        self.join_button.clicked.connect(self.joining)
        self.clear_button = link_button(tr("Clear"), TEXT_SOFT, self)
        self.clear_button.clicked.connect(self.cleared)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 8, 10, 8)
        row.setSpacing(12)
        for widget in (icon, self._said, self.compare_button, self.join_button, self.clear_button):
            row.addWidget(widget)
        self.hide()

    def show_count(self, count: int) -> None:
        self.count = count
        self._said.setText(
            tr("Pick one more") if count == 1 else ntr("{n} selected", "{n} selected", count)
        )
        self.join_button.setEnabled(count > 1)
        # Only two can be told apart; a recording cannot be picked at all.
        self.compare_button.setVisible(count == 2)
        self.setVisible(count > 0)

    def keep_to(self, middle: float, bottom: float) -> None:
        self.layout().activate()
        self.adjustSize()
        self.move(round(middle - self.width() / 2), round(bottom - self.height()))
        self.raise_()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        panel(painter, QRectF(self.rect()), 10, PANEL)
        painter.end()
