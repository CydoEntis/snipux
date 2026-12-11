"""A label with a look of its own."""

from __future__ import annotations

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QLabel, QWidget

from ..design import tokens
from .fonts import ui_font


class SectionHeading(QLabel):
    """The uppercase rule above a group of settings."""

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(text.upper(), parent)
        font = ui_font(10.5, 600)
        font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 110)
        self.setFont(font)
        self.setStyleSheet(f"color: {tokens.Win.TEXT_SECTION};")
