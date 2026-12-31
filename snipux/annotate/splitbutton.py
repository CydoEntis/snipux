"""A footer's buttons: a plain one, and one with a menu on its end."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QHBoxLayout, QMenu, QPushButton, QWidget

from .. import design
from ..winchrome import ui_font

_HEIGHT = 32
_RADIUS = 8
# Tone -> background, hovered background, text, ring.
_TONES = {
    "plain": ("rgba(255, 255, 255, 0.07)", "rgba(255, 255, 255, 0.12)", "#e6e7e9", None),
    "accent": ("#b6e34d", "#c3ea6b", "#12160a", None),
    "on": (
        "rgba(182, 227, 77, 0.14)", "rgba(182, 227, 77, 0.22)", "#d4f08a",
        "rgba(182, 227, 77, 0.30)",
    ),
}


def footer_button(text: str, tone: str = "plain", icon: str = "") -> QPushButton:
    button = QPushButton(text)
    if icon:
        button.setIcon(design.icon(icon, _TONES[tone][2]))
        button.setIconSize(QSize(14, 14))
    button.setFont(ui_font(12.5, 600 if tone == "accent" else 500))
    button.setFixedHeight(_HEIGHT)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    # The keys are the window's: Space on a focused button would press it.
    button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    button.setStyleSheet(_style(tone, (_RADIUS, _RADIUS)))
    return button


class SplitButton(QWidget):
    """`main` does the thing; `caret` opens what else there is."""

    def __init__(self, text: str, caret_tip: str, tone: str = "plain", icon: str = ""):
        super().__init__()
        self.main = footer_button(text, tone, icon)
        self.caret = footer_button("", tone)
        self.caret.setFixedWidth(28)
        self.caret.setIconSize(QSize(12, 12))
        self.caret.setToolTip(caret_tip)
        self.caret.setAccessibleName(caret_tip)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(1)
        row.addWidget(self.main)
        row.addWidget(self.caret)
        self.tone = ""
        # What the caret opens, where that is a plain menu.
        self.menu: QMenu | None = None
        self.set_tone(tone)

    def set_tone(self, tone: str) -> None:
        self.tone = tone
        self.main.setStyleSheet(_style(tone, (_RADIUS, 0)))
        self.caret.setStyleSheet(_style(tone, (0, _RADIUS)))
        self.caret.setIcon(design.icon("chevron", _TONES[tone][2]))


def _style(tone: str, radii: tuple[int, int]) -> str:
    background, hover, text, ring = _TONES[tone]
    left, right = radii
    border = f"1px solid {ring}" if ring else "none"
    return (
        f"QPushButton {{ background: {background}; color: {text}; border: {border};"
        f" padding: 0 {14 if left else 6}px;"
        f" border-top-left-radius: {left}px; border-bottom-left-radius: {left}px;"
        f" border-top-right-radius: {right}px; border-bottom-right-radius: {right}px; }}"
        f"QPushButton:hover:enabled {{ background: {hover}; }}"
        "QPushButton:disabled { color: #5b5e65; background: rgba(255, 255, 255, 0.04); }"
        "QPushButton:focus { border: 1px solid #c9cbd0; }"
    )
