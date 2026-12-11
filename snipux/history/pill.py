"""The few things done most, at the top right of a card's picture."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QMouseEvent, QPainter
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from .. import design
from ..design import tokens
from ..i18n import tr
from .actions import Action
from .metrics import BUTTON_HOVER, PILL_BUTTON, PILL_ICON, TEXT_SOFT, WELL
from .paint import faded, panel

PILL_ACTIONS = (Action.COPY, Action.SAVE, Action.EDIT, Action.PIN, Action.DELETE)
ICONS = {
    Action.COPY: "copy", Action.SAVE: "save", Action.EDIT: "pen", Action.PIN: "pin",
    Action.DELETE: "trash", Action.FLOAT: "window", Action.FOLDER: "folder",
}


class Pill(QWidget):
    asked = Signal(object)      # an Action

    def __init__(self, actions: list[Action], pinned: bool, parent: QWidget):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        self.buttons: dict[Action, QPushButton] = {}
        for action in PILL_ACTIONS:
            if action in actions:
                self.buttons[action] = button = self._button(action, pinned)
                row.addWidget(button)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.adjustSize()

    def _button(self, action: Action, pinned: bool) -> QPushButton:
        label = tr("Unpin") if action is Action.PIN and pinned else action.label
        colour = tokens.Color.ACCENT if action is Action.PIN and pinned else TEXT_SOFT
        button = QPushButton(self)
        button.setIcon(design.icon(ICONS[action], colour))
        button.setIconSize(QSize(PILL_ICON, PILL_ICON))
        button.setFixedSize(PILL_BUTTON, PILL_BUTTON)
        button.setToolTip(f"{label}  {action.keys}")
        button.setAccessibleName(label)
        # The keys do the same to the card that is selected.
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setProperty("action", action)
        button.setStyleSheet(
            "QPushButton { background: transparent; border: 0; border-radius: 6px; }"
            f"QPushButton:hover {{ background: {BUTTON_HOVER}; }}"
        )
        button.clicked.connect(self._on_clicked)
        return button

    def _on_clicked(self) -> None:
        self.asked.emit(self.sender().property("action"))

    # Between the buttons is still the pill's, not a click on the card.
    def mousePressEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        panel(painter, QRectF(self.rect()), 8, faded(WELL, 0.88))
        painter.end()
