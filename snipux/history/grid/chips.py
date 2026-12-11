"""The filters, in a row, each with how many it would show."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from ...winchrome import ui_font
from ..metrics import CHIP_H, PANEL, TEXT, TEXT_ICON, WELL
from ..paint import css
from .filtering import ALL, FILTERS


class FilterChips(QWidget):
    chosen = Signal(str)

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.filter = ALL
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.buttons = {name: self._chip(name) for name in FILTERS}
        for button in self.buttons.values():
            row.addWidget(button)
        self.show_counts(dict.fromkeys(FILTERS, 0))
        self.choose(ALL)

    def _chip(self, name: str) -> QPushButton:
        chip = QPushButton(self)
        chip.setCheckable(True)
        chip.setFixedHeight(CHIP_H)
        chip.setFont(ui_font(13.0, 500))
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        chip.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        chip.setProperty("name", name)
        chip.setStyleSheet(
            f"QPushButton {{ background: {PANEL}; color: {TEXT_ICON};"
            f" border: 1px solid {css('#ffffff', 0.08)};"
            f" border-radius: {CHIP_H // 2}px; padding: 0 12px; }}"
            "QPushButton:hover { color: #ffffff; }"
            f"QPushButton:checked {{ background: {TEXT}; color: {WELL}; border-color: {TEXT}; }}"
        )
        chip.clicked.connect(self._on_clicked)
        return chip

    def show_counts(self, counts: dict[str, int]) -> None:
        for name, button in self.buttons.items():
            button.setText(f"{FILTERS[name]}  {counts[name]}")
        self.adjustSize()

    def choose(self, name: str) -> None:
        self.filter = name
        for each, button in self.buttons.items():
            button.setChecked(each == name)

    def _on_clicked(self) -> None:
        name = self.sender().property("name")
        self.choose(name)
        self.chosen.emit(name)
