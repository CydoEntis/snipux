"""The two labels with a look of their own."""

from __future__ import annotations

from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QLabel, QWidget

from ..design import tokens
from .fonts import _mono_font, _ui_font


class SectionHeading(QLabel):
    """The uppercase rule above a group of settings."""

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(text.upper(), parent)
        font = _ui_font(10.5, 600)
        font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 110)
        self.setFont(font)
        self.setStyleSheet(f"color: {tokens.Win.TEXT_SECTION};")


class Badge(QLabel):
    """The dimension cluster that floats over an editor's canvas -- the
    review window's and the player's alike, which is why it lives here.

    Above the image in z-order, so it is never occluded by it however
    large the snip is.
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFont(_mono_font(11.5))
        self.setStyleSheet(
            "background: rgba(18, 20, 24, 0.88);"
            f" border: 1px solid {tokens.Win.SEGMENT_BORDER};"
            " border-radius: 8px; padding: 5px 9px;"
            f" color: {tokens.Win.TEXT_SECONDARY};"
        )
