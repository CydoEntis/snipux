"""The fields a guide's words are written in."""

from __future__ import annotations

from PySide6.QtWidgets import QLineEdit

from ..design import tokens
from ..winchrome import ui_font


def line_field(asks: str, size: float) -> QLineEdit:
    field = QLineEdit()
    field.setPlaceholderText(asks)
    field.setAccessibleName(asks)
    field.setFont(ui_font(size, 500))
    win = tokens.Win
    field.setStyleSheet(
        f"QLineEdit {{ background: {win.CONTROL_BG}; color: {win.TEXT_PRIMARY};"
        f" border: 1px solid {win.CONTROL_BORDER};"
        f" border-radius: {tokens.WinMetric.CONTROL_RADIUS}px; padding: 8px 10px; }}"
        f"QLineEdit:focus {{ border-color: {tokens.Color.ACCENT}; }}"
    )
    return field
