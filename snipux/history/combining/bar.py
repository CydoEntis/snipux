"""What is said of the picked ones, over the bottom of the recents."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ...design import tokens
from ...i18n import ntr, tr
from ...winchrome import AccentButton, SecondaryButton, ui_font

_PAD, _GAP, _RADIUS = 12, 10, 12


class PickedBar(QWidget):
    joining = Signal()
    comparing = Signal()
    cleared = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self._said = QLabel()
        self._said.setFont(ui_font(13.0, 500))
        self._said.setStyleSheet(f"color: {tokens.Win.TEXT_PRIMARY}; background: transparent;")
        self.clear_button = SecondaryButton(tr("Clear"))
        self.clear_button.clicked.connect(self.cleared)
        self.compare_button = SecondaryButton(tr("Compare"))
        self.compare_button.setToolTip(tr("Box what changed from the older one to the newer"))
        self.compare_button.clicked.connect(self.comparing)
        self.join_button = AccentButton(tr("Join"))
        self.join_button.clicked.connect(self.joining)
        for button in (self.clear_button, self.compare_button, self.join_button):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        row = QHBoxLayout(self)
        row.setContentsMargins(_PAD + 4, _PAD, _PAD, _PAD)
        row.setSpacing(_GAP)
        row.addWidget(self._said)
        row.addWidget(self.clear_button)
        row.addWidget(self.compare_button)
        row.addWidget(self.join_button)
        self.hide()

    def show_count(self, count: int) -> None:
        self._said.setText(tr("Pick one more") if count == 1 else ntr("{n} picked", "{n} picked", count))
        self.join_button.setEnabled(count > 1)
        # Only two can be told apart; a recording cannot be picked at all.
        self.compare_button.setVisible(count == 2)
        self.setVisible(count > 0)

    def keep_to(self, middle: float, bottom: float) -> None:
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
        painter.setPen(QPen(QColor(tokens.Win.CONTROL_BORDER_HOVER), 1))
        painter.setBrush(QColor(tokens.Win.WINDOW_BG))
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), _RADIUS, _RADIUS
        )
        painter.end()
