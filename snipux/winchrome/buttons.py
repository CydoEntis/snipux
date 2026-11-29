"""The two buttons with words on them."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QPushButton, QWidget

from ..design import tokens
from .fonts import _ui_font


class SecondaryButton(QPushButton):
    """The neutral button: Cancel, Choose..., Show in Folder, Save As..."""

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(_ui_font(12.5, 500))
        self.setFixedHeight(tokens.WinMetric.FOOTER_BTN_H)
        win, metric = tokens.Win, tokens.WinMetric
        self.setStyleSheet(
            f"QPushButton {{ background: {win.CONTROL_BG};"
            f" border: 1px solid {win.CONTROL_BORDER};"
            f" border-radius: {metric.CONTROL_RADIUS}px;"
            f" color: {win.TEXT_SECONDARY}; padding: 0 14px; }}"
            f"QPushButton:hover {{ background: {win.CONTROL_BG_HOVER};"
            f" border-color: {win.CONTROL_BORDER_HOVER}; }}"
            f"QPushButton:focus {{ border-color: {win.ICON_IDLE}; }}"
            f"QPushButton:disabled {{ color: {win.TEXT_DISABLED}; }}"
        )


class AccentButton(QPushButton):
    """The one primary action per window -- Save in Settings, Copy in review."""

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(_ui_font(12.5, 600))
        self.setFixedHeight(tokens.WinMetric.FOOTER_BTN_H)
        metric = tokens.WinMetric
        self.setStyleSheet(
            f"QPushButton {{ background: {tokens.Color.ACCENT}; border: none;"
            f" border-radius: {metric.CONTROL_RADIUS}px;"
            f" color: {tokens.Color.ACCENT_FG}; padding: 0 16px; }}"
            f"QPushButton:focus {{ border: 1px solid {tokens.Win.FOCUS_RING};"
            f" padding: 0 15px; }}"
            f"QPushButton:disabled {{ background: {tokens.Win.CONTROL_BG};"
            f" color: {tokens.Win.TEXT_DISABLED}; }}"
        )
