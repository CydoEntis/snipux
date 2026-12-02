"""A row of buttons, one of which is chosen."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from ...design import tokens
from ...winchrome import ui_font


class Choices(QWidget):
    chosen = pyqtSignal(str)

    def __init__(self, names: tuple[str, ...]):
        super().__init__()
        self.buttons: dict[str, QPushButton] = {}
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        for name in names:
            button = _button(name)
            button.clicked.connect(self._on_clicked)
            self.buttons[name] = button
            row.addWidget(button)

    def rename(self, name: str, shown: str) -> None:
        self.buttons[name].setText(shown)

    def choose(self, name: str) -> None:
        for each, button in self.buttons.items():
            button.setChecked(each == name)

    def _on_clicked(self) -> None:
        self.chosen.emit(self.sender().property("name"))


def _button(name: str) -> QPushButton:
    button = QPushButton(name)
    button.setProperty("name", name)
    button.setCheckable(True)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    button.setFont(ui_font(12.5, 500))
    button.setFixedHeight(tokens.WinMetric.FOOTER_BTN_H)
    win, metric = tokens.Win, tokens.WinMetric
    button.setStyleSheet(
        f"QPushButton {{ background: {win.CONTROL_BG}; color: {win.TEXT_SECONDARY};"
        f" border: 1px solid {win.CONTROL_BORDER};"
        f" border-radius: {metric.CONTROL_RADIUS}px; padding: 0 12px; }}"
        f"QPushButton:hover {{ border-color: {win.CONTROL_BORDER_HOVER}; }}"
        f"QPushButton:checked {{ color: {win.TEXT_PRIMARY};"
        f" border-color: {tokens.Color.ACCENT}; }}"
    )
    return button
