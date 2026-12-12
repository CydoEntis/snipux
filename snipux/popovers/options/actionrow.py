"""The pop-up's buttons: Clear all marks, or Duplicate and Delete."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QWidget

from . import panel
from .state import Action

_DANGER = ("rgba(255, 107, 94, 0.12)", "#ff9b91")
_PLAIN = ("rgba(255, 255, 255, 0.07)", panel.TEXT)


class ActionRow(QWidget):
    actionPicked = Signal(str)

    def __init__(self):
        super().__init__()
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(6)
        self.buttons: dict = {}
        self._actions: tuple[Action, ...] = ()

    def show_actions(self, actions: tuple[Action, ...]) -> None:
        if actions == self._actions:
            return
        self._actions = actions
        for button in self.buttons.values():
            self._row.removeWidget(button)
            button.hide()
            button.deleteLater()
        self.buttons = {}
        for action in actions:
            button = panel.button(action.label)
            button.setText(action.label)
            button.setFixedHeight(30)
            button.setEnabled(action.enabled)
            panel.style_button(button, *(_DANGER if action.danger else _PLAIN), radius=7)
            button.clicked.connect(
                lambda _=False, n=action.name: self.actionPicked.emit(n)
            )
            self.buttons[action.name] = button
            self._row.addWidget(button, 1)
