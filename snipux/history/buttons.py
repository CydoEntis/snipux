"""The buttons the recents' own bars are made of."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QPushButton, QWidget

from .. import design
from ..design import tokens
from ..winchrome import ui_font
from .metrics import ARROW, BUTTON_BG, BUTTON_HOVER, CHOSEN, HOVER, PANEL, TEXT, TEXT_ICON
from .paint import css


def icon_button(icon: str, name: str, parent: QWidget, tip: str = "") -> QPushButton:
    """32 pixels square, filled while checked."""
    button = QPushButton(parent)
    button.setIcon(design.icon(icon, TEXT_ICON))
    button.setIconSize(QSize(17, 17))
    button.setFixedSize(32, 32)
    _plain(button, name, tip or name)
    button.setStyleSheet(
        "QPushButton { background: transparent; border: 0; border-radius: 6px; }"
        f"QPushButton:hover {{ background: {HOVER}; }}"
        f"QPushButton:checked {{ background: {CHOSEN}; }}"
    )
    return button


def round_button(icon: str, name: str, parent: QWidget) -> QPushButton:
    """The arrows at either side."""
    button = QPushButton(parent)
    button.setIcon(design.icon(icon, TEXT))
    button.setIconSize(QSize(20, 20))
    button.setFixedSize(ARROW, ARROW)
    _plain(button, name, name)
    button.setStyleSheet(
        f"QPushButton {{ background: {css(PANEL, 0.9)}; border: 1px solid {css('#ffffff', 0.08)};"
        f" border-radius: {ARROW // 2}px; }}"
        f"QPushButton:hover {{ background: {HOVER}; }}"
        "QPushButton:disabled { background: transparent; border-color: transparent; }"
    )
    return button


def text_button(text: str, parent: QWidget | None = None, *, icon: str = "") -> QPushButton:
    button = QPushButton(text, parent)
    if icon:
        button.setIcon(design.icon(icon, TEXT))
        button.setIconSize(QSize(15, 15))
    _plain(button, text, "")
    button.setFixedHeight(34)
    button.setStyleSheet(
        f"QPushButton {{ background: {BUTTON_BG}; color: {TEXT}; border: 0;"
        " border-radius: 8px; padding: 0 12px; }"
        f"QPushButton:hover {{ background: {BUTTON_HOVER}; }}"
        f"QPushButton:disabled {{ color: {tokens.Win.TEXT_DISABLED}; }}"
    )
    return button


def go_button(text: str, parent: QWidget | None = None, *, icon: str = "") -> QPushButton:
    """The one in the accent colour."""
    button = text_button(text, parent)
    if icon:
        button.setIcon(design.icon(icon, tokens.Color.ACCENT_FG))
        button.setIconSize(QSize(15, 15))
    button.setFont(ui_font(13.0, 600))
    button.setStyleSheet(
        f"QPushButton {{ background: {tokens.Color.ACCENT}; color: {tokens.Color.ACCENT_FG};"
        " border: 0; border-radius: 8px; padding: 0 14px; }"
        f"QPushButton:disabled {{ background: {BUTTON_BG}; color: {tokens.Win.TEXT_DISABLED}; }}"
    )
    return button


def link_button(text: str, colour: str, parent: QWidget | None = None) -> QPushButton:
    button = QPushButton(text, parent)
    _plain(button, text, "")
    button.setFont(ui_font(13.0, 600))
    button.setStyleSheet(
        f"QPushButton {{ background: transparent; color: {colour}; border: 0;"
        " border-radius: 6px; padding: 4px 6px; }"
        f"QPushButton:hover {{ background: {HOVER}; }}"
    )
    return button


def _plain(button: QPushButton, name: str, tip: str) -> None:
    button.setFont(ui_font(13.0, 500))
    button.setAccessibleName(name)
    button.setToolTip(tip)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    # The keys are the overlay's.
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
