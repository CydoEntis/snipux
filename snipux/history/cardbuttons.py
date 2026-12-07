"""The big buttons in the middle of a card's picture."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtWidgets import QPushButton, QWidget

from .. import design
from ..design import tokens
from .metrics import BUTTON, BUTTON_GAP, BUTTON_ICON


class CardButton(QPushButton):
    def __init__(self, icon: str, name: str, parent: QWidget):
        super().__init__(parent)
        self.setIcon(design.icon(icon, tokens.Win.ICON_ACTIVE))
        self.setIconSize(QSize(BUTTON_ICON, BUTTON_ICON))
        self.setFixedSize(BUTTON, BUTTON)
        self.setToolTip(name)
        self.setAccessibleName(name)
        # The keys do the same to the card that has the keyboard, so these
        # need no stop of their own on the way along.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setStyleSheet(_style(tokens.Win.CONTROL_BORDER_HOVER))
        self.hide()

    def warn(self) -> None:
        """Red when pointed at."""
        self.setStyleSheet(_style(tokens.Win.CLOSE_HOVER))


def put_in_middle(buttons: list[CardButton], face: QRectF) -> None:
    """Side by side, in the middle of `face`."""
    wide = len(buttons) * BUTTON + (len(buttons) - 1) * BUTTON_GAP
    at = face.center() - QPointF(wide, BUTTON) / 2
    for place, button in enumerate(buttons):
        button.move(round(at.x()) + place * (BUTTON + BUTTON_GAP), round(at.y()))


def _style(hover: str) -> str:
    win = tokens.Win
    return (
        f"QPushButton {{ background: {win.CONTROL_BG};"
        f" border: 1px solid {win.CONTROL_BORDER_HOVER}; border-radius: {BUTTON // 2}px; }}"
        f"QPushButton:hover {{ background: {hover}; }}"
    )
